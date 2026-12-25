# Lakehouse ingest console in R Shiny.
# Run from the repo root: shiny::runApp("r")

library(shiny)

csv_path <- ".demo-output/hub_rollup.csv"

ui <- page_sidebar(
  title = "Lakehouse hub rollup (R)",
  sidebar = sidebar(
    selectInput("hub", "Hub", choices = c("all")),
    helpText("Reads .demo-output/hub_rollup.csv.")
  ),
  tableOutput("hubs")
)

server <- function(input, output, session) {
  rollup <- reactive({
    if (!file.exists(csv_path)) {
      return(data.frame(note = "run the ingest loop first"))
    }
    read.csv(csv_path, stringsAsFactors = FALSE)
  })

  observe({
    rows <- rollup()
    if ("hub" %in% names(rows)) {
      updateSelectInput(session, "hub", choices = c("all", sort(unique(rows$hub))))
    }
  })

  output$hubs <- renderTable({
    rows <- rollup()
    if (!identical(input$hub, "all") && "hub" %in% names(rows)) {
      rows <- rows[rows$hub == input$hub, , drop = FALSE]
    }
    rows
  })
}

shinyApp(ui, server)
