import logging
from typing import cast

# plot import
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from pydpeet.process.analyze.configs.battery_config import _BatteryConfigClass
from pydpeet.process.analyze.soc import (
    SocMethod,
    add_soc,
)
from pydpeet.process.sequence.configs.config import (
    PrimitiveConfig,
    SequenceOverviewConfig,
)
from pydpeet.process.sequence.step_analyzer import (
    add_primitive_segments,
    extract_sequence_overview,
)
from pydpeet.process.sequence.utils.postprocessing.filter_df import filter_and_split_df_by_blocks
from pydpeet.utils.guardrails import _guardrail_boolean, _guardrail_dataframe


def extract_ocv_iocv(
    min_pause_length: float = 120,
    min_loops: float = 70,
    visualize: bool = True,
    df_primitives: pd.DataFrame = None,
    df: pd.DataFrame = None,
    config: _BatteryConfigClass = None,
) -> list[pd.DataFrame]:
    """
    Compute iOCV blocks from given DataFrames.

    The input is segmented into iOCV sequences, filtered by minimum pause length
    and number of loops, and returned as one DataFrame per valid iOCV block. Each
    block contains the last measurement of every included rest segment and an
    ``iOCV_type`` column indicating whether it originates from a charge or a
    discharge sequence. Optionally, the voltage-over-SOC curves are plotted.

    Exactly one of ``df`` or ``df_primitives`` must be provided. SOC is computed
    automatically if it is not already present in ``df_primitives``; in that case
    a valid battery ``config`` is required.

    Parameters
    ----------
    min_pause_length : float
        Minimum duration of a rest segment in seconds to be considered an iOCV
        pause. Blocks whose shortest pause is below this value are discarded.
    min_loops : float
        Minimum number of rest segments (unique ``ID`` values) an iOCV block must
        contain. Blocks with fewer are discarded.
    visualize : bool
        Whether to plot the extracted charge and discharge iOCV curves over SOC.
    df_primitives : pandas.DataFrame or None
        Pre-segmented primitives DataFrame. Must contain ``Test_Time[s]``,
        ``Type``, ``Duration``, ``ID`` and ``Voltage[V]`` columns, plus ``SOC``
        unless SOC has to be computed. Mutually exclusive with ``df``.
    df : pandas.DataFrame or None
        Raw measurement DataFrame. Must contain ``Voltage[V]``, ``Current[A]``
        and ``Test_Time[s]`` columns; primitive segments are added internally.
        Mutually exclusive with ``df_primitives``.
    config : _BatteryConfigClass or None
        Battery configuration used for the SOC calculation. Required when ``df``
        is given or when ``df_primitives`` does not already contain ``SOC``; may
        be ``None`` otherwise.

    Returns
    -------
    list of pandas.DataFrame
        One DataFrame per valid iOCV block, each with an ``iOCV_type`` column
        (``"Charge"``, ``"Discharge"`` or ``"Unknown"``). Empty and invalid
        blocks are omitted.

    """

    if df is None and df_primitives is None:
        logging.warning("extract_ocv_iocv: missing input data - provide either 'df' or 'df_primitives'.")
        raise ValueError("Please provide either df or df_primitives!")

    if df is not None and df_primitives is not None:
        logging.warning("extract_ocv_iocv: both 'df' and 'df_primitives' given - provide only one.")
        raise ValueError("Please provide either df or df_primitives, not both!")

    # config is only needed when SOC has to be computed. Callers that already supply
    # a df_primitives with an 'SOC' column do not need one (e.g. extract_ocv_dva_ica).
    if config is None and (
        df is not None or not isinstance(df_primitives, pd.DataFrame) or "SOC" not in df_primitives.columns
    ):
        logging.warning(
            "extract_ocv_iocv: required parameter 'config' is missing (None); "
            "a valid BatteryConfig is needed to compute SOC/capacity."
        )
        raise ValueError("config must be provided to extract_ocv_iocv when SOC must be computed.")

    required_columns_dtypes_primitives = [
        ("Test_Time[s]", float),
        ("Type", str),
        ("Duration", float),
        ("ID", int),
        ("Voltage[V]", float),
    ]
    required_columns_dtypes_df = [("Voltage[V]", float), ("Current[A]", float), ("Test_Time[s]", float)]
    required_columns_primitives = [col for col, _ in required_columns_dtypes_primitives]
    required_columns_df = [col for col, _ in required_columns_dtypes_df]

    # Guardrail checks for scalar parameters
    _guardrail_boolean(visualize, hard_fail_none=True, hard_fail_wrong_type=True)

    # Process based on which input is provided
    if df is not None:
        _guardrail_dataframe(
            df,
            hard_fail_missing_required_columns=(True, required_columns_df),
            hard_fail_wrong_column_dtypes=(True, required_columns_dtypes_df),
            hard_fail_inf_values=(False, required_columns_df),
            hard_fail_nan_values=(False, required_columns_df),
            hard_fail_none_values=(False, required_columns_df),
        )

        df.drop_duplicates(subset=["Test_Time[s]"], inplace=True)
        df.dropna(subset=["Test_Time[s]"], inplace=True)
        df = df.sort_values("Test_Time[s]")

        df_primitives = add_primitive_segments(
            df=df,
            config=PrimitiveConfig.OCV_ANALYSIS_DEFAULT,
        )
    elif df_primitives is not None:
        _guardrail_dataframe(
            df_primitives,
            hard_fail_missing_required_columns=(True, required_columns_primitives),
            hard_fail_wrong_column_dtypes=(True, required_columns_dtypes_primitives),
            hard_fail_inf_values=(False, required_columns_primitives),
            hard_fail_nan_values=(False, required_columns_primitives),
            hard_fail_none_values=(False, required_columns_primitives),
        )

    logging.info("Checking if SOC exists in dataframe...")

    if "SOC" in df_primitives.columns:
        logging.info("SOC already exists in df_primitives, skipping SOC calculation...")
    else:
        logging.info("SOC column does not exist in df_primitives, adding it...")
        df_primitives = add_soc(
            df=df_primitives,
            df_primitives=df_primitives,
            standard_method=SocMethod.WITH_RESET_WHEN_FULL,
            config=config,
        )

    df_segments_and_sequences = extract_sequence_overview(df_primitives, config=SequenceOverviewConfig.OCV)

    # Applying Rules for iOCV Sequences
    _rules = ["Discharge_iOCV", "Charge_iOCV"]
    _STANDARD_COLUMNS = [
        "Test_Time[s]",
        "Voltage[V]",
        "Current[A]",
        "Power[W]",
    ]
    logging.info("Applying rules and standard columns to compute iOCV blocks...")
    dfs_per_block = filter_and_split_df_by_blocks(
        df_segments_and_sequences=df_segments_and_sequences,
        df_primitives=df_primitives,
        rules=_rules,
        # standard_columns=_STANDARD_COLUMNS,
        combine_op="or",
        print_blocks=True,
    )

    logging.info("Filtering iOCV Points...")

    # Filtering iOCV Points
    dfs_per_block = [df[df["Type"] == "Rest"] for df in dfs_per_block[0]]
    # Drop rows with NaN in Test_Time[s] to avoid idxmax returning NaN indices
    for df in dfs_per_block:
        if df["Test_Time[s]"].isna().any():
            logging.warning("NaN values found in Test_Time[s] of df in dfs_per_block, dropping them...")
            df.dropna(subset=["Test_Time[s]"], inplace=True)
    dfs_per_block = [df for df in dfs_per_block if not df.empty]
    dfs_per_block = [df.loc[df.groupby("ID")["Test_Time[s]"].idxmax()] for df in dfs_per_block]
    dfs_per_block = [df for df in dfs_per_block if df["ID"].nunique() >= min_loops]
    dfs_per_block = [df for df in dfs_per_block if df["Duration"].min() >= min_pause_length]

    logging.info("Filtering iOCV Charge and Discharge blocks...")

    dfs_with_type = []
    for df_block in dfs_per_block:
        if df_block.empty:
            continue

        first_id = df_block["ID"].iloc[0]
        matching_row = df_segments_and_sequences[df_segments_and_sequences["ID"] == first_id]

        if matching_row.empty:
            iocv_type = "Unknown"
        elif matching_row["Charge_iOCV"].iloc[0] != 0:
            iocv_type = "Charge"
        elif matching_row["Discharge_iOCV"].iloc[0] != 0:
            iocv_type = "Discharge"
        else:
            iocv_type = "Unknown"

        df_block["iOCV_type"] = iocv_type
        dfs_with_type.append(df_block)

    dfs_per_block = dfs_with_type

    if visualize:
        logging.info("Plotting iOCV curves...")

        fig, ax1 = plt.subplots(figsize=(12, 8))
        ax1.set_xlabel("SOC", fontsize=15)
        ax1.set_ylabel("Voltage[V]", fontsize=15, color="blue")
        ax1.tick_params(axis="y", labelcolor="b", labelsize=15)
        ax1.tick_params(axis="x", labelsize=15)

        # Separate Charge and Discharge blocks
        charge_blocks = [df for df in dfs_per_block if df["iOCV_type"].iloc[0] == "Charge"]
        discharge_blocks = [df for df in dfs_per_block if df["iOCV_type"].iloc[0] == "Discharge"]

        # Custom colormaps
        charge_cmap = LinearSegmentedColormap.from_list("charge_cmap", ["green", "blue"])
        discharge_cmap = LinearSegmentedColormap.from_list("discharge_cmap", ["red", "yellow"])

        for i, df in enumerate(charge_blocks):
            color = charge_cmap(i / max(len(charge_blocks) - 1, 1))
            label = f"Charge iOCV {i + 1}"
            ax1.plot(df["SOC"], df["Voltage[V]"], color=color, label=label, linewidth=2, linestyle="-", markersize=1)

        for i, df in enumerate(discharge_blocks):
            color = discharge_cmap(i / max(len(discharge_blocks) - 1, 1))
            label = f"Discharge iOCV {i + 1}"
            ax1.plot(df["SOC"], df["Voltage[V]"], color=color, label=label, linewidth=2, linestyle="-", markersize=1)

        # Combine legends
        handles1, labels1 = ax1.get_legend_handles_labels()
        ax1.legend(handles1, labels1, loc="lower right", fontsize=15)
        ax1.set_title("iOCV over SOC", fontsize=15)
        ax1.grid(True, linestyle="--", alpha=0.7)

        plt.tight_layout()
        plt.show()

    logging.info("Returning Dataframe with iOCV blocks...")

    # filter_and_split_df_by_blocks and the pandas operations above are untyped in
    # the mypy hook environment, so make the public return type explicit here.
    return cast(list[pd.DataFrame], dfs_per_block)
