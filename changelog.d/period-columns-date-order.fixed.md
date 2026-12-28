- **Period columns turned into rows keep the file's date order.** Headings such as `02/01/2026` were always read day
  first, so in a month-first file February's figures went to 2 January, whatever the date setting said. Figures in a
  column with some words in it now use the file's decimal mark too: `2,5` became 25.
