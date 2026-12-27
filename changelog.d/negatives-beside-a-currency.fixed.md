- **A negative in brackets with its currency outside them is read.** `$(1,234.50)` and `(500) SAR` came back as nothing,
  so the cell was empty in the dataset, or the whole column became text. `kr. 500` was read as 0.50 and is now 500.
