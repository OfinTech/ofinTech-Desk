- **A budget's amounts written as text are read as they are meant.** `12.500,00` in a Spanish or French budget was read
  as 12.50, `Rs. 500` as 0.50, and `500-` and `$(1,200)` lost their minus sign. The file's own total was read the same way,
  so its check could still pass. The decimal mark is now settled for the column, as it is for an import.
