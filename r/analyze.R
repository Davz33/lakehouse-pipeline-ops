# Hub rollup from the ingest run.
# Usage: Rscript r/analyze.R .demo-output/hub_rollup.csv

args <- commandArgs(trailingOnly = TRUE)
path <- if (length(args) >= 1) args[[1]] else ".demo-output/hub_rollup.csv"
if (!file.exists(path)) {
  stop(paste("missing", path, "- run python -m lakehouse_pipeline_ops first"))
}

rows <- read.csv(path, stringsAsFactors = FALSE)
print(rows)
if ("cleaned_rows" %in% names(rows)) {
  cat("cleaned total:", sum(as.numeric(rows$cleaned_rows), na.rm = TRUE), "\n")
}
if ("delayed_rows" %in% names(rows)) {
  cat("delayed total:", sum(as.numeric(rows$delayed_rows), na.rm = TRUE), "\n")
}
