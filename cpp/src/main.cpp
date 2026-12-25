// Land shipment CSVs, quarantine a bad row, write a
// partitioned table, repair older dates, and close on the contract.

#include <algorithm>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <cstdint>
#include <functional>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

struct Row {
    std::string shipment_id;
    std::string hub;
    std::string status;
    std::string delay_hours;
    std::string event_date;
};

struct QuarantineItem {
    int line_number;
    std::string shipment_id;
    std::string column;
    std::string reason;
    std::string source;
};

struct Counts {
    int landed;
    int cleaned;
    int quarantined;
    int repaired;
    int stale_partitions;
    int contract_breaks;
    int partitions;
    int delayed;
};

static std::string trim(const std::string& text) {
    size_t start = 0;
    while (start < text.size() && std::isspace(static_cast<unsigned char>(text[start]))) {
        start += 1;
    }
    size_t end = text.size();
    while (end > start && std::isspace(static_cast<unsigned char>(text[end - 1]))) {
        end -= 1;
    }
    return text.substr(start, end - start);
}

static std::string upper(std::string text) {
    for (char& ch : text) {
        ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
    }
    return text;
}

static std::string lower(std::string text) {
    for (char& ch : text) {
        ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    }
    return text;
}

static std::vector<std::string> split_csv(const std::string& line) {
    std::vector<std::string> fields;
    std::string field;
    std::stringstream stream(line);
    while (std::getline(stream, field, ',')) {
        fields.push_back(field);
    }
    if (!line.empty() && line.back() == ',') {
        fields.push_back("");
    }
    return fields;
}

static std::vector<std::string> read_lines(const fs::path& path) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot open " + path.string());
    }
    std::vector<std::string> lines;
    std::string line;
    while (std::getline(in, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        if (!line.empty()) {
            lines.push_back(line);
        }
    }
    return lines;
}

static std::string read_text(const fs::path& path) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot open " + path.string());
    }
    std::ostringstream out;
    out << in.rdbuf();
    return out.str();
}

static std::string json_string(const std::string& text, const std::string& key) {
    std::string needle = "\"" + key + "\"";
    auto pos = text.find(needle);
    if (pos == std::string::npos) {
        return "";
    }
    pos = text.find(':', pos);
    pos = text.find('"', pos);
    auto end = text.find('"', pos + 1);
    return text.substr(pos + 1, end - pos - 1);
}

static int json_int(const std::string& text, const std::string& key) {
    std::string needle = "\"" + key + "\"";
    auto pos = text.find(needle);
    pos = text.find(':', pos);
    return std::stoi(text.substr(pos + 1));
}

static bool parse_int(const std::string& text, int& value) {
    if (text.empty()) {
        return false;
    }
    size_t i = 0;
    if (text[0] == '-' || text[0] == '+') {
        i = 1;
    }
    if (i >= text.size()) {
        return false;
    }
    for (; i < text.size(); ++i) {
        if (!std::isdigit(static_cast<unsigned char>(text[i]))) {
            return false;
        }
    }
    value = std::stoi(text);
    return true;
}

static bool parse_ymd(const std::string& text, int& y, int& m, int& d) {
    if (text.size() != 10 || text[4] != '-' || text[7] != '-') {
        return false;
    }
    if (!parse_int(text.substr(0, 4), y) || !parse_int(text.substr(5, 2), m)
        || !parse_int(text.substr(8, 2), d)) {
        return false;
    }
    return m >= 1 && m <= 12 && d >= 1 && d <= 31;
}

static int days_from_civil(int y, unsigned m, unsigned d) {
    y -= m <= 2;
    const int era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + static_cast<int>(doe) - 719468;
}

static int date_ord(const std::string& text) {
    int y = 0;
    int m = 0;
    int d = 0;
    parse_ymd(text, y, m, d);
    return days_from_civil(y, static_cast<unsigned>(m), static_cast<unsigned>(d));
}

static std::map<std::string, std::string> row_map(
    const std::vector<std::string>& header,
    const std::vector<std::string>& cols
) {
    std::map<std::string, std::string> raw;
    for (size_t i = 0; i < header.size(); ++i) {
        raw[header[i]] = i < cols.size() ? cols[i] : "";
    }
    return raw;
}

static std::string field(const std::map<std::string, std::string>& raw, const std::string& key) {
    auto found = raw.find(key);
    if (found == raw.end()) {
        return "";
    }
    return trim(found->second);
}

static std::pair<std::string, std::string> row_fault(
    const std::map<std::string, std::string>& raw,
    const std::set<std::string>& hubs
) {
    std::string shipment_id = field(raw, "shipment_id");
    std::string hub = upper(field(raw, "hub"));
    std::string status = lower(field(raw, "status"));
    std::string delay_text = field(raw, "delay_hours");
    std::string event_date = field(raw, "event_date");
    int delay = 0;
    int y = 0;
    int m = 0;
    int d = 0;

    if (shipment_id.empty()) {
        return {"shipment_id", "required"};
    }
    if (hub.empty()) {
        return {"hub", "required"};
    }
    if (hubs.find(hub) == hubs.end()) {
        return {"hub", "unknown hub"};
    }
    if (status.empty()) {
        return {"status", "required"};
    }
    if (status != "in_transit" && status != "delayed" && status != "delivered") {
        return {"status", "not a status"};
    }
    if (event_date.empty()) {
        return {"event_date", "required"};
    }
    if (!parse_ymd(event_date, y, m, d)) {
        return {"event_date", "not a date"};
    }
    if (delay_text.empty()) {
        return {"delay_hours", "required"};
    }
    if (!parse_int(delay_text, delay)) {
        return {"delay_hours", "not an integer"};
    }
    if (delay < 0) {
        return {"delay_hours", "negative"};
    }
    return {"", ""};
}

static Row clean_row(const std::map<std::string, std::string>& raw) {
    int delay = 0;
    parse_int(field(raw, "delay_hours"), delay);
    return Row{
        field(raw, "shipment_id"),
        upper(field(raw, "hub")),
        lower(field(raw, "status")),
        std::to_string(delay),
        field(raw, "event_date"),
    };
}

static void split_rows(
    const fs::path& path,
    const std::string& source,
    const std::set<std::string>& hubs,
    std::set<std::string>& seen,
    std::vector<Row>& cleaned,
    std::vector<QuarantineItem>& quarantined,
    int& landed
) {
    if (!fs::is_regular_file(path)) {
        return;
    }
    auto lines = read_lines(path);
    if (lines.empty()) {
        return;
    }
    auto header = split_csv(lines[0]);
    for (size_t i = 1; i < lines.size(); ++i) {
        landed += 1;
        auto raw = row_map(header, split_csv(lines[i]));
        auto fault = row_fault(raw, hubs);
        std::string shipment_id = field(raw, "shipment_id");
        int line_number = static_cast<int>(i) + 1;
        if (!fault.first.empty()) {
            quarantined.push_back(
                QuarantineItem{line_number, shipment_id, fault.first, fault.second, source}
            );
            continue;
        }
        Row row = clean_row(raw);
        if (seen.find(row.shipment_id) != seen.end()) {
            quarantined.push_back(
                QuarantineItem{line_number, row.shipment_id, "shipment_id", "duplicate", source}
            );
            continue;
        }
        seen.insert(row.shipment_id);
        cleaned.push_back(row);
    }
}

static void write_csv(
    const fs::path& path,
    const std::vector<std::string>& header,
    const std::vector<std::vector<std::string>>& rows
) {
    fs::create_directories(path.parent_path());
    std::ofstream out(path);
    for (size_t i = 0; i < header.size(); ++i) {
        if (i) {
            out << ',';
        }
        out << header[i];
    }
    out << '\n';
    for (const auto& row : rows) {
        for (size_t i = 0; i < row.size(); ++i) {
            if (i) {
                out << ',';
            }
            out << row[i];
        }
        out << '\n';
    }
}

static std::string quarantine_fingerprint(const QuarantineItem& item) {
    std::ostringstream key;
    key << item.source << '|' << item.line_number << '|' << item.column << '|' << item.reason
        << '|' << item.shipment_id;
    std::hash<std::string> hasher;
    std::ostringstream out;
    out << std::hex << std::setw(8) << std::setfill('0') << (hasher(key.str()) & 0xffffffffULL);
    return out.str();
}

static std::vector<std::map<std::string, std::string>> load_data_rows(const fs::path& path) {
    std::vector<std::map<std::string, std::string>> rows;
    if (!fs::is_regular_file(path)) {
        return rows;
    }
    auto lines = read_lines(path);
    if (lines.empty()) {
        return rows;
    }
    auto header = split_csv(lines[0]);
    for (size_t i = 1; i < lines.size(); ++i) {
        rows.push_back(row_map(header, split_csv(lines[i])));
    }
    return rows;
}

static std::vector<std::string> schema_columns(const std::string& schema) {
  return {"shipment_id", "hub", "status", "delay_hours", "event_date"};
}

static std::pair<fs::path, fs::path> resolve_layout(const fs::path& root) {
    if (fs::is_regular_file(root / "fixtures" / "shipments.csv")) {
        return {root / "fixtures", root / ".demo-output"};
    }
    if (fs::is_regular_file(root / "shipments.csv")) {
        fs::path out = root.filename() == "fixtures" ? root.parent_path() / ".demo-output"
                                                     : root / ".demo-output";
        return {root, out};
    }
    throw std::runtime_error("no shipments.csv under " + root.string());
}

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cerr << "usage: lakehouse_loop <repo-or-fixtures-root> [--counts]\n";
        return 2;
    }
    bool counts_only = false;
    for (int i = 2; i < argc; ++i) {
        if (std::string(argv[i]) == "--counts") {
            counts_only = true;
        }
    }

    fs::path fixtures;
    fs::path out;
    try {
        auto layout = resolve_layout(argv[1]);
        fixtures = layout.first;
        out = layout.second;
    } catch (const std::runtime_error& err) {
        std::cerr << err.what() << "\n";
        return 2;
    }

    std::string schema = read_text(fixtures / "schema.json");
    std::string table = json_string(schema, "table");
    if (table.empty()) {
        table = "shipments";
    }
    std::string clock = read_text(fixtures / "clock.json");
    std::string as_of = json_string(clock, "as_of");
    int stale_after = json_int(clock, "stale_after_hours");
    int as_of_hour = 0;
    if (as_of.size() >= 13) {
        parse_int(as_of.substr(11, 2), as_of_hour);
    }
    int as_of_day = date_ord(as_of.substr(0, 10));

    std::set<std::string> hubs;
    auto hub_lines = read_lines(fixtures / "hubs.csv");
    auto hub_header = split_csv(hub_lines[0]);
    for (size_t i = 1; i < hub_lines.size(); ++i) {
        auto raw = row_map(hub_header, split_csv(hub_lines[i]));
        std::string hub = upper(field(raw, "hub"));
        if (!hub.empty()) {
            hubs.insert(hub);
        }
    }

    std::vector<std::map<std::string, std::string>> raw_landed =
        load_data_rows(fixtures / "shipments.csv");
    const auto raw_late = load_data_rows(fixtures / "late_arrivals.csv");
    raw_landed.insert(raw_landed.end(), raw_late.begin(), raw_late.end());

    std::set<std::string> seen;
    std::vector<Row> cleaned;
    std::vector<QuarantineItem> quarantined;
    int landed = 0;
    split_rows(fixtures / "shipments.csv", "shipments.csv", hubs, seen, cleaned, quarantined, landed);

    int newest = -1;
    bool have_newest = false;
    for (const auto& row : cleaned) {
        int ord = date_ord(row.event_date);
        if (!have_newest || ord > newest) {
            newest = ord;
            have_newest = true;
        }
    }

    std::vector<Row> late_clean;
    split_rows(
        fixtures / "late_arrivals.csv",
        "late_arrivals.csv",
        hubs,
        seen,
        late_clean,
        quarantined,
        landed
    );

    std::vector<Row> repairs;
    std::vector<Row> late_current;
    for (const auto& row : late_clean) {
        if (have_newest && date_ord(row.event_date) < newest) {
            repairs.push_back(row);
        } else {
            late_current.push_back(row);
        }
    }

    std::vector<Row> table_rows = cleaned;
    table_rows.insert(table_rows.end(), repairs.begin(), repairs.end());
    table_rows.insert(table_rows.end(), late_current.begin(), late_current.end());

    std::vector<Row> delayed;
    for (const auto& row : cleaned) {
        if (row.status == "delayed") {
            delayed.push_back(row);
        }
    }
    for (const auto& row : late_current) {
        if (row.status == "delayed") {
            delayed.push_back(row);
        }
    }

    std::map<std::pair<std::string, std::string>, std::vector<Row>> groups;
    std::map<std::pair<std::string, std::string>, int> actual;
    for (const auto& row : table_rows) {
        auto key = std::make_pair(row.event_date, row.hub);
        groups[key].push_back(row);
        actual[key] += 1;
    }

    if (fs::exists(out)) {
        fs::remove_all(out);
    }
    fs::path table_dir = out / table;
    std::map<std::pair<std::string, std::string>, std::uintmax_t> part_bytes;
    for (const auto& item : groups) {
        fs::path part = table_dir / ("event_date=" + item.first.first) / ("hub=" + item.first.second)
            / "part-000.csv";
        std::vector<std::vector<std::string>> rows;
        for (const auto& row : item.second) {
            rows.push_back(
                {row.shipment_id, row.hub, row.status, row.delay_hours, row.event_date}
            );
        }
        write_csv(
            part,
            {"shipment_id", "hub", "status", "delay_hours", "event_date"},
            rows
        );
        part_bytes[item.first] = fs::file_size(part);
    }

    std::vector<std::vector<std::string>> delayed_csv;
    for (const auto& row : delayed) {
        delayed_csv.push_back(
            {row.shipment_id, row.hub, row.status, row.delay_hours, row.event_date}
        );
    }
    write_csv(
        out / "delayed.csv",
        {"shipment_id", "hub", "status", "delay_hours", "event_date"},
        delayed_csv
    );

    std::vector<std::vector<std::string>> quarantine_csv;
    for (const auto& item : quarantined) {
        quarantine_csv.push_back(
            {item.source,
             std::to_string(item.line_number),
             item.shipment_id,
             item.column,
             item.reason,
             quarantine_fingerprint(item)}
        );
    }
    write_csv(
        out / "quarantine.csv",
        {"source", "line_number", "shipment_id", "column", "reason", "fingerprint"},
        quarantine_csv
    );

    const int landed_for_stats = static_cast<int>(raw_landed.size());
  std::vector<std::vector<std::string>> null_stats;
  for (const auto& column : schema_columns(schema)) {
    int null_count = 0;
    for (const auto& raw : raw_landed) {
      if (field(raw, column).empty()) {
        null_count += 1;
      }
    }
    double rate = landed_for_stats ? (100.0 * null_count / landed_for_stats) : 0.0;
    std::ostringstream rate_text;
    rate_text << std::fixed << std::setprecision(1) << rate;
    null_stats.push_back(
        {column,
         std::to_string(landed_for_stats),
         std::to_string(null_count),
         rate_text.str()}
    );
  }
  write_csv(
      out / "column_null_stats.csv",
      {"column", "landed", "null_count", "null_rate_pct"},
      null_stats
  );

    std::vector<std::vector<std::string>> freshness;
    int stale_count = 0;
    for (const auto& item : groups) {
        int age = (as_of_day * 24 + as_of_hour) - (date_ord(item.first.first) * 24);
        bool stale = age > stale_after;
        if (stale) {
            stale_count += 1;
        }
        freshness.push_back(
            {item.first.first, item.first.second, std::to_string(age), stale ? "yes" : "no"}
        );
    }
    write_csv(out / "freshness.csv", {"event_date", "hub", "age_hours", "stale"}, freshness);

    std::vector<std::vector<std::string>> breaks;
    std::set<std::pair<std::string, std::string>> expected_keys;
    auto contract_lines = read_lines(fixtures / "partition_contract.csv");
    auto contract_header = split_csv(contract_lines[0]);
    for (size_t i = 1; i < contract_lines.size(); ++i) {
        auto raw = row_map(contract_header, split_csv(contract_lines[i]));
        auto key = std::make_pair(trim(field(raw, "event_date")), upper(field(raw, "hub")));
        expected_keys.insert(key);
        int expected_rows = 0;
        parse_int(field(raw, "expected_rows"), expected_rows);
        int got = actual.count(key) ? actual[key] : 0;
        std::string reason;
        if (!actual.count(key)) {
            reason = "missing partition";
        } else if (got != expected_rows) {
            reason = "count mismatch";
        } else {
            continue;
        }
        breaks.push_back(
            {key.first, key.second, std::to_string(expected_rows), std::to_string(got), reason}
        );
    }
    for (const auto& item : actual) {
        if (expected_keys.find(item.first) != expected_keys.end()) {
            continue;
        }
        breaks.push_back(
            {item.first.first, item.first.second, "", std::to_string(item.second), "unexpected partition"}
        );
    }
    write_csv(
        out / "contract_breaks.csv",
        {"event_date", "hub", "expected_rows", "actual_rows", "reason"},
        breaks
    );

    std::map<std::string, std::uintmax_t> bytes_by_hub;
    std::set<std::pair<std::string, std::string>> counted;
    for (const auto& row : table_rows) {
        auto key = std::make_pair(row.event_date, row.hub);
        if (counted.find(key) != counted.end()) {
            continue;
        }
        counted.insert(key);
        auto found = part_bytes.find(key);
        if (found != part_bytes.end()) {
            bytes_by_hub[row.hub] += found->second;
        }
    }

    Counts counts{
        landed,
        static_cast<int>(table_rows.size()),
        static_cast<int>(quarantined.size()),
        static_cast<int>(repairs.size()),
        stale_count,
        static_cast<int>(breaks.size()),
        static_cast<int>(groups.size()),
        static_cast<int>(delayed.size()),
    };

    std::string max_event;
    for (const auto& row : table_rows) {
        if (max_event.empty() || row.event_date > max_event) {
            max_event = row.event_date;
        }
    }
    std::ofstream watermark(out / "ingest_watermark.json");
    watermark << "{\n"
              << "  \"as_of\": \"" << as_of << "\",\n"
              << "  \"max_event_date\": \"" << max_event << "\",\n"
              << "  \"landed\": " << counts.landed << ",\n"
              << "  \"cleaned\": " << counts.cleaned << ",\n"
              << "  \"partitions\": " << counts.partitions << "\n"
              << "}\n";
    std::ofstream close_json(out / "close.json");
    close_json << "{\n"
               << "  \"landed\": " << counts.landed << ",\n"
               << "  \"cleaned\": " << counts.cleaned << ",\n"
               << "  \"quarantined\": " << counts.quarantined << ",\n"
               << "  \"repaired\": " << counts.repaired << ",\n"
               << "  \"stale_partitions\": " << counts.stale_partitions << ",\n"
               << "  \"contract_breaks\": " << counts.contract_breaks << ",\n"
               << "  \"ok\": " << (counts.contract_breaks ? "false" : "true") << "\n"
               << "}\n";

    std::ostringstream report;
    report << "operator report\n"
           << "landed=" << counts.landed << "\n"
           << "dropped=" << (counts.landed - counts.cleaned) << "\n"
           << "cleaned=" << counts.cleaned << "\n"
           << "delayed=" << counts.delayed << "\n"
           << "quarantined=" << counts.quarantined << "\n"
           << "repaired=" << counts.repaired << "\n"
           << "stale_partitions=" << counts.stale_partitions << "\n"
           << "contract_breaks=" << counts.contract_breaks << "\n"
           << "partitions=" << counts.partitions << "\n"
           << "output=" << out.string() << "\n"
           << "column null rates:\n";
    bool any_null = false;
    for (const auto& row : null_stats) {
        if (row[2] == "0") {
            continue;
        }
        any_null = true;
        report << "  column=" << row[0] << " null_count=" << row[2]
               << " null_rate_pct=" << row[3] << "\n";
    }
    if (!any_null) {
        report << "  none\n";
    }
    report << "delayed shipments:\n";
    for (const auto& row : delayed) {
        report << "  " << row.shipment_id << " hub=" << row.hub
               << " delay_hours=" << row.delay_hours << " date=" << row.event_date << "\n";
    }
    report << "stale partitions:\n";
    for (const auto& row : freshness) {
        if (row[3] != "yes") {
            continue;
        }
        report << "  event_date=" << row[0] << " hub=" << row[1] << " age_hours=" << row[2] << "\n";
    }
    report << "contract breaks:\n";
    for (const auto& row : breaks) {
        report << "  event_date=" << row[0] << " hub=" << row[1]
               << " expected=" << (row[2].empty() ? "-" : row[2]) << " actual=" << row[3]
               << " reason=" << row[4] << "\n";
    }
    report << "quarantine:\n";
    for (const auto& item : quarantined) {
        report << "  source=" << item.source << " line=" << item.line_number
               << " id=" << (item.shipment_id.empty() ? "-" : item.shipment_id)
               << " column=" << item.column << " reason=" << item.reason
               << " fingerprint=" << quarantine_fingerprint(item) << "\n";
    }
    report << "hub partition bytes:\n";
    for (const auto& item : bytes_by_hub) {
        report << "  hub=" << item.first << " partition_bytes=" << item.second << "\n";
    }
    report << "close landed=" << counts.landed << " cleaned=" << counts.cleaned
           << " quarantined=" << counts.quarantined << " repaired=" << counts.repaired
           << " stale_partitions=" << counts.stale_partitions
           << " contract_breaks=" << counts.contract_breaks << "\n";

    std::ofstream report_file(out / "report.txt");
    report_file << report.str();

    if (counts_only) {
        std::cout << "landed\t" << counts.landed << "\n"
                  << "cleaned\t" << counts.cleaned << "\n"
                  << "quarantined\t" << counts.quarantined << "\n"
                  << "repaired\t" << counts.repaired << "\n"
                  << "stale_partitions\t" << counts.stale_partitions << "\n"
                  << "contract_breaks\t" << counts.contract_breaks << "\n"
                  << "partitions\t" << counts.partitions << "\n"
                  << "delayed\t" << counts.delayed << "\n";
    } else {
        std::cout << report.str();
    }
    return counts.contract_breaks ? 1 : 0;
}
