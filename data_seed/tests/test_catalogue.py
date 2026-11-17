import re

from seed import catalogue
from seed.catalogue import BASE_PRODUCT_ATTRIBUTES, BUSINESS_GROUPS, PRODUCT_CATALOGUE
from seed.config import GenConfig
from seed.generators.reference import reference_rows

ENGINE_CATEGORIES = {"PERSONAL_LOAN", "ASSET_FINANCING"}  # the only loan categories Collections / Delinquency / the seeder understand


def test_catalogue_codes_are_unique_valid_and_do_not_clash_with_the_generators_products():
    codes = [p.code for p in PRODUCT_CATALOGUE]
    assert len(codes) == len(set(codes))
    assert all(re.fullmatch(r"[A-Z][A-Z0-9-]{1,28}", c) for c in codes)
    generated = {r["product_code"] for r in reference_rows(GenConfig())["products"]}
    assert not generated & set(codes)


def test_each_product_maps_onto_an_engine_category_and_a_known_business_group_with_sane_terms():
    for p in PRODUCT_CATALOGUE:
        assert p.category in ENGINE_CATEGORIES, p.code
        assert p.business_group in BUSINESS_GROUPS, p.code
        assert p.method in ("REDUCING_BALANCE", "FLAT_RATE"), p.code
        assert p.terms and all(1 <= t <= 120 for t in p.terms), p.code  # the simulator caps terms at 120 months
        assert 0 <= p.rate_range[0] <= p.rate_range[1] <= 60, p.code
        assert 0 < p.principal_range[0] <= p.principal_range[1], p.code
        assert p.name.startswith("Synthetic "), p.code  # clearly fictional, never a real bank's product


def test_every_business_group_in_the_brief_is_represented_and_special_asset_management_is_not_a_product():
    assert {p.business_group for p in PRODUCT_CATALOGUE} == set(BUSINESS_GROUPS)
    assert not any("asset management" in p.name.lower() or "npl" in p.family.lower() for p in PRODUCT_CATALOGUE)


def test_catalogue_ids_are_deterministic_and_use_the_generators_id_scheme():
    a, b = catalogue.rows(), catalogue.rows()
    assert [r["product_id"] for r in a] == [r["product_id"] for r in b]
    assert len({r["product_id"] for r in a}) == len(a)
    gen = {r["product_code"]: r["product_id"] for r in reference_rows(GenConfig())["products"]}
    # same namespace: the id of a generator product is what product_id() would compute for its code
    assert all(catalogue.product_id(code) == pid for code, pid in gen.items())


def test_generator_products_stay_exactly_three_so_the_portfolio_mapping_is_unchanged_and_carry_their_group():
    # portfolio.py builds {category: product_id} from these rows; extra products there would silently change which product accounts use
    prods = reference_rows(GenConfig())["products"]
    assert sorted(p["product_code"] for p in prods) == ["AF-SYN", "CC-SYN", "PL-SYN"]
    for p in prods:
        for k, v in BASE_PRODUCT_ATTRIBUTES[p["product_code"]].items():
            assert p["config"][k] == v


def test_catalogue_config_has_the_keys_the_ui_and_services_read():
    for r in catalogue.rows():
        cfg = r["config"]
        assert {"terms", "method", "rate_range", "principal_range", "family", "business_group", "source"} <= set(cfg)
        assert cfg["source"] == "CATALOGUE"  # not "SIMULATOR": those are the ones a user adds on the Product types page
