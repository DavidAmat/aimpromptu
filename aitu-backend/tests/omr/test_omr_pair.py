"""Plan 02 phase 9: the signs of the network pair (``symnet.union_signs``). a4 gives every map; a6 adds the alterations a4 does not see. Named after the pages that showed
each case."""

import numpy as np

from aitu_backend.omr import symnet
from aitu_backend.omr.symnet import union_signs


def peaks(**rows):
    out = {c: np.zeros((0, 3)) for c in symnet.CENTRES}
    out.update({k: np.array(v, dtype=float).reshape(-1, 3) for k, v in rows.items()})
    return out


def test_mazurkas_p142_a_natural_a4_scores_under_its_floor_comes_from_the_second_network():
    got = union_signs(peaks(acc_natural=[[1210, 917, 0.29]]), peaks(acc_natural=[[1210, 918, 0.68]]))
    assert got["acc_natural"].tolist() == [[1210, 918, 0.68]]  # a4's unsure peak gives way, one sign stays


def test_polonaises_p125_a_sign_a4_is_sure_of_stays_as_a4_reads_it():
    """a4 reads the two flats of a split double flat (the reader joins them); the second network sees no sign or another one there."""
    main = peaks(acc_flat=[[430, 1720, 0.74], [455, 1719, 0.62]])
    got = union_signs(main, peaks(acc_natural=[[452, 1721, 0.5]]))
    assert got["acc_flat"].tolist() == main["acc_flat"].tolist() and len(got["acc_natural"]) == 0


def test_piano_concerto_1_p40_a_weak_sign_of_the_second_network_is_not_added():
    got = union_signs(peaks(), peaks(acc_dsharp=[[2142, 1299, 0.33]]))
    assert len(got["acc_dsharp"]) == 0


def test_etudes_p95_a_sure_sign_where_a4_has_none_is_added():
    got = union_signs(peaks(acc_natural=[[674, 3097, 0.91]]), peaks(acc_natural=[[641, 3105, 0.43], [674, 3097, 0.9]]))
    assert sorted(got["acc_natural"].tolist()) == [[641, 3105, 0.43], [674, 3097, 0.91]]


def test_the_other_maps_are_the_first_networks():
    got = union_signs(peaks(head_black=[[10, 10, 0.9]], acc_sharp=[[5, 5, 0.8]]), peaks(head_black=[[50, 50, 0.9]], dot=[[60, 60, 0.9]]))
    assert got["head_black"].tolist() == [[10, 10, 0.9]] and len(got["dot"]) == 0 and got["acc_sharp"].tolist() == [[5, 5, 0.8]]
