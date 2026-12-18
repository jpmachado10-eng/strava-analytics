import numpy as np
import pandas as pd
from data.preprocessing import clean_streams


def test_invalid_samples_removed_but_zero_power_kept():
    df = pd.DataFrame({"time": [0, 1, 2, 3, 3, 4], "heartrate": [100, 300, 120, 130, 130, 10],
                       "watts": [0, 200, -5, 5000, 5000, 0], "altitude": [10, 11, 9999, 12, 12, 13],
                       "velocity_smooth": [5, 5, 50, 5, 5, 5], "distance": [0, 5, 10, 8, 8, 20]})
    c = clean_streams(df)
    assert len(c) == 5                                              # duplicate timestamp dropped
    assert np.isnan(c.loc[c.time == 1, "heartrate"]).all() and np.isnan(c.loc[c.time == 4, "heartrate"]).all()
    assert c.loc[c.time == 0, "watts"].iloc[0] == 0                 # legit zero watts preserved
    assert np.isnan(c.loc[c.time == 2, "watts"]).all() and np.isnan(c.loc[c.time == 3, "watts"]).all()
    assert np.isnan(c.loc[c.time == 2, "altitude"]).all() and np.isnan(c.loc[c.time == 2, "velocity_smooth"]).all()
    assert c["distance"].is_monotonic_increasing


def test_distance_derived_from_speed_ignores_dropouts():
    df = pd.DataFrame({"time": [0, 1, 2, 500, 501], "velocity_smooth": [5, 5, 5, 5, 5]})
    c = clean_streams(df)
    assert c["distance"].iloc[-1] == 15    # the 500 s dropout is not integrated as riding
