import io
from pathlib import Path

import pandas as pd

from pydpeet.utils.guardrails import _guardrail_empty_file

_HEADER = "Freq(Hz)"
_REQUIRED = ("Freq(Hz)", "Time(Sec)", "Z'(a)", "Z''(b)")
_DATETIME_FORMAT = "%m-%d-%Y %H:%M:%S"


def _to_dataframe(input_path: str) -> tuple[pd.DataFrame, str]:
    """
    Parses the input files in the .z format from the AMETEK Cycler into a pandas DataFrame.

    Parameters:
    input_path (str): Path to the input file.

    Returns:
    (pd.DataFrame, str): A tuple containing the DataFrame with data and metadata as a string.
    """
    _guardrail_empty_file(input_path)

    if Path(input_path).suffix.lower() != ".z":
        raise ValueError("File type must be .z.")

    lines = [line.strip() for line in Path(input_path).read_text(encoding="latin-1").splitlines() if line.strip()]
    header_index = next((i for i, line in enumerate(lines) if line.startswith(_HEADER)), None)
    header = lines[header_index] if header_index is not None else ""
    delimiter = next((char for char in "\t;," if char in header), None)
    columns = [field.strip() for field in header.split(delimiter)]

    if header_index is None:
        raise ValueError(f"No ZPLOT2 header (starting with '{_HEADER}') found in '{input_path}'")
    if not set(_REQUIRED).issubset(columns):
        raise ValueError(f"Invalid ZPLOT2 header in '{input_path}': expected {list(_REQUIRED)}, got {columns}")

    data_lines: list[str] = []

    metadata_lines = lines[:header_index]
    for line in lines[header_index + 1 :]:
        (metadata_lines if line.startswith(_HEADER) or line == "End Comments" else data_lines).append(line)
    meta = {key: value.strip() for line in metadata_lines for key, _, value in [line.partition(":")]}

    df = pd.read_csv(io.StringIO("\n".join(data_lines)), sep=delimiter, names=columns, on_bad_lines="warn")

    # backfill the Date_Time using the start Date_Time given in the metadata + Time(Sec) for each line
    df["Date_Time"] = (
        pd.to_datetime(f"{meta.get('Date', '')} {meta.get('Time', '')}", format=_DATETIME_FORMAT, errors="coerce")
        + pd.to_timedelta(pd.to_numeric(df["Time(Sec)"], errors="coerce"), unit="s", errors="coerce")
    ).dt.floor("s")

    return df, "\n".join(metadata_lines)
