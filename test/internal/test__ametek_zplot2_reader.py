"""Tests for the AMETEK VersaStudio ZPLOT2 ASCII (``.z``) reader."""

import pandas as pd
import pytest

from pydpeet.io.configs.config import ReadConfig
from pydpeet.io.device.parstat_2_60_6_0_z.reader import _to_dataframe
from pydpeet.utils.guardrails import _guardrail_unknown_filetype

ZPLOT2_CONTENT = """ZPLOT2 ASCII
  Measured Data, VersaStudio:   2.60.6.0
  Experiment Type:            Sweep Frequency, Control Voltage
  Date:                       9-26-2022
  Time:                       15:23:9
  Data Points:                2
  Freq(Hz)\tAmpl\tBias\tTime(Sec)\tZ'(a)\tZ''(b)\tGD\tErr\tRange
End Comments
1.000000E+04\t0.0000E-00\t1.5000E-00\t1.245027E+04\t7.4606E-02\t1.7630E-03\t0.0000E-00\t0\t2

1.000000E+03\t0.0000E-00\t1.5000E-00\t1.245217E+04\t7.9080E-02\t-4.9362E-03\t0.0000E-00\t0\t2
"""

STANDARD_COLUMNS = [
    "Meta_Data",
    "Step_Count",
    "Voltage[V]",
    "Current[A]",
    "Temperature[°C]",
    "Test_Time[s]",
    "Date_Time",
    "EIS_f[Hz]",
    "EIS_Z_Real[Ohm]",
    "EIS_Z_Imag[Ohm]",
    "EIS_DC[A]",
]


@pytest.fixture
def z_file(tmp_path):
    path = tmp_path / "measurement.z"
    path.write_text(ZPLOT2_CONTENT, encoding="latin-1")
    return path


def test_reader_parses_metadata_header_and_rows(z_file):
    df, metadata = _to_dataframe(str(z_file))

    assert len(df) == 2
    assert list(df.columns)[:5] == ["Freq(Hz)", "Ampl", "Bias", "Time(Sec)", "Z'(a)"]
    assert df["Freq(Hz)"].tolist() == [10000.0, 1000.0]
    assert df["Z'(a)"].tolist() == [0.074606, 0.079080]
    assert df["Z''(b)"].tolist() == [0.001763, -0.0049362]
    assert "Step_Count" not in df.columns
    assert df["Date_Time"].tolist() == pd.to_datetime(["2022-09-26 18:50:39", "2022-09-26 18:50:41"]).tolist()
    assert "ZPLOT2 ASCII" in metadata
    assert "End Comments" in metadata
    assert "Freq(Hz)" not in metadata


def test_full_conversion_with_explicit_config(z_file):
    import pydpeet

    df = pydpeet.read(config="versastudio_zplot2_2_60_6_0", input_path=str(z_file))

    assert list(df.columns) == STANDARD_COLUMNS
    assert df["Step_Count"].isna().all()
    assert df["Voltage[V]"].tolist() == [1.5, 1.5]
    assert df["Test_Time[s]"].round(5).tolist() == [12450.27, 12452.17]
    assert df["EIS_f[Hz]"].tolist() == [10000.0, 1000.0]
    assert df["EIS_Z_Real[Ohm]"].tolist() == [0.074606, 0.079080]
    assert df["EIS_Z_Imag[Ohm]"].tolist() == [0.001763, -0.0049362]
    assert df["Date_Time"].tolist() == pd.to_datetime(["2022-09-26 18:50:39", "2022-09-26 18:50:41"]).tolist()
    assert "ZPLOT2 ASCII" in df.loc[0, "Meta_Data"]


def test_datetime_is_start_offset_plus_elapsed_time(z_file):
    import pydpeet

    df = pydpeet.read(config="versastudio_zplot2_2_60_6_0", input_path=str(z_file))

    expected = pd.Timestamp("2022-09-26 15:23:09") + pd.to_timedelta(df["Test_Time[s]"].astype(int), unit="s")
    assert df["Date_Time"].tolist() == expected.tolist()


def test_scientific_notation_zero_test_time(tmp_path):
    import pydpeet

    path = tmp_path / "zero_time.z"
    path.write_text(ZPLOT2_CONTENT.replace("1.245027E+04", "0.0000E-00"), encoding="latin-1")

    df = pydpeet.read(config="versastudio_zplot2_2_60_6_0", input_path=str(path))

    assert df["Test_Time[s]"].iloc[0] == 0.0
    assert df["Test_Time[s]"].dtype == "float64"
    assert df["Date_Time"].iloc[0] == pd.Timestamp("2022-09-26 15:23:09")


def test_non_numeric_elapsed_time_gives_nat(tmp_path):
    path = tmp_path / "bad_time.z"
    path.write_text(ZPLOT2_CONTENT.replace("1.245217E+04", "not-a-time"), encoding="latin-1")

    df, _ = _to_dataframe(str(path))

    assert not pd.isna(df["Date_Time"].iloc[0])
    assert pd.isna(df["Date_Time"].iloc[1])


def test_z_is_a_known_filetype(z_file):
    assert _guardrail_unknown_filetype(str(z_file)) is True


def test_auto_detection_selects_zplot2(z_file):
    import pydpeet

    df = pydpeet.read(input_path=str(z_file))

    assert len(df) == 2
    assert df["EIS_f[Hz]"].iloc[0] == 10000.0


def test_missing_header_raises(tmp_path):
    path = tmp_path / "broken.z"
    path.write_text("ZPLOT2 ASCII\nno header here\n", encoding="latin-1")

    with pytest.raises(ValueError, match="No ZPLOT2 header"):
        _to_dataframe(str(path))


def test_no_data_rows_returns_empty_dataframe(tmp_path):
    path = tmp_path / "no_data.z"
    path.write_text(ZPLOT2_CONTENT.split("End Comments")[0] + "End Comments\n", encoding="latin-1")

    df, metadata = _to_dataframe(str(path))

    assert df.empty
    assert list(df.columns)[:5] == ["Freq(Hz)", "Ampl", "Bias", "Time(Sec)", "Z'(a)"]
    assert "End Comments" in metadata


def test_wrong_extension_raises(tmp_path):
    path = tmp_path / "measurement.txt"
    path.write_text(ZPLOT2_CONTENT, encoding="latin-1")

    with pytest.raises(ValueError, match="File type must be .z"):
        _to_dataframe(str(path))


def test_unparseable_timestamp_does_not_fail_conversion(tmp_path):
    import pydpeet

    path = tmp_path / "bad_date.z"
    path.write_text(ZPLOT2_CONTENT.replace("9-26-2022", "not-a-date"), encoding="latin-1")

    df = pydpeet.read(config="versastudio_zplot2_2_60_6_0", input_path=str(path))

    assert len(df) == 2
    assert df["Date_Time"].isna().all()


def test_config_aliases():
    assert ReadConfig._from_string("versastudio_zplot2_2_60_6_0") is ReadConfig.Parstat_2_60_6_0_z
