- **Amounts grouped in lakh and crore settle how a file is read.** `1,23,456.00` now counts as a figure with a decimal
  point. A file that has it beside `12,500` no longer warns that nothing shows the decimal mark, and in a file with
  semicolons, or beside `12.500`, the column is no longer imported as text. A money column that groups some figures in
  lakh and others in thousands (`1,23,456.00` and `1,234,567.00`) is refused, with one figure of each named (#230).
