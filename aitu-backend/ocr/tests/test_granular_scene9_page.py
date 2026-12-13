"""3B.4.18: the G8 page tags, order and legend (no files read)."""

from lab.granular.scene9 import page as P


def test_tags_of_a_changed_crop():
    assert P.crop_tags(changed=True, fams=["columnas", "pequenas"], crit_base=5, crit_new=2, doubtful=False, set_names=["gval"]) == ["pequenas", "columnas", "mejor", "gval"]
    assert P.crop_tags(changed=True, fams=[], crit_base=1, crit_new=2, doubtful=True, set_names=["pdev"]) == ["otro", "peor", "dudosa", "pdev"]


def test_unchanged_crop_has_only_its_sets():
    assert P.crop_tags(changed=False, fams=["pequenas"], crit_base=3, crit_new=3, doubtful=False, set_names=["gval", "pdev"]) == ["gval", "pdev"]


def test_order_worse_then_better_then_changed_then_rest():
    items = [{"id": i, "critical": c, "minor": 0} for i, c in (("rest", 9), ("chg", 1), ("better", 0), ("worse", 2))]
    tags = {"chg": ["pequenas"], "better": ["mejor", "columnas"], "worse": ["peor", "otro"], "rest": []}
    assert [d["id"] for d in P.order_items(items, tags)] == ["worse", "better", "chg", "rest"]


def test_legend_says_what_is_not_an_error():
    rojo, naranja, nada = (P.INTRO.index(w) for w in ("Rojo", "Naranja", "No es error"))
    assert rojo < naranja < nada
    assert "ligaduras" in P.INTRO[nada:] and "blanca" in P.INTRO[nada:]
    assert "puntillo" in P.INTRO[naranja:nada] and "puntillo" not in P.INTRO[rojo:naranja]
