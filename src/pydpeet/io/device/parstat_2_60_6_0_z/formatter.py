import pandas as pd

from pydpeet.io.utils.formatter_utils import _absolute_time_timedate_typecast, _round_testtime


def _get_data_into_format(df: pd.DataFrame) -> pd.DataFrame:
    """Bring a mapped AMETEK ``.z`` EIS data frame into the unified format."""
    df = _round_testtime(df)
    df = _absolute_time_timedate_typecast(df)

    return df
