# Map raw-data column names (left) to standardized column names (right)
_COLUMN_MAP = {
    "Freq(Hz)": "EIS_f[Hz]",
    "Bias": "Voltage[V]",
    "Time(Sec)": "Test_Time[s]",
    "Date_Time": "Date_Time",
    "Z'(a)": "EIS_Z_Real[Ohm]",
    "Z''(b)": "EIS_Z_Imag[Ohm]",
}

# Default columns of the standardized format
# which are not present in the raw data files.
_MISSING_REQUIRED_COLUMNS = [
    "Step_Count",
    "Current[A]",
    "Temperature[°C]",
    "EIS_DC[A]",
]
