"""Code may only answer, or let an answer through, when it is certain. Most of these questions are traps."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import chat, grounding as g


def chunk(text, heading, kind="table", page=1, n=1):
    return {"id": n, "doc_id": 1, "name": "DDS standard", "loc": "Page %d" % page, "page": page, "heading": heading,
            "kind": kind, "text": text, "doc_kind": "PDF"}


def table(*rows):
    lines = ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join([lines[0], "|" + " --- |" * len(rows[0])] + lines[1:])


TANK = chunk(table(("Tank diameter (m)", "Hold time (h)", "Settlement points"), ("Up to 15", "24", "8"), ("Above 15", "48", "16")),
             "5.4 HYDROSTATIC TEST")
BOLT = chunk(table(("Bolt size", "Flange rating", "Torque (Nm)", "Lubricant"), ("M20", "150#", "190", "Molybdenum"),
                   ("M20", "300#", "215", "Molybdenum"), ("M24", "300#", "370", "Molybdenum"), ("M27", "600#", "540", "Nickel")), "Bolt Torque")
SPAN = chunk(table(("Pipe size (inch)", "Maximum span (m)"), ("2", "3.0"), ("4", "4.3"), ("6", "5.2"), ("8", "5.8")), "6.1 PIPE SUPPORT SPACING")
RULES = chunk("6.1.1 The maximum span between supports for carbon steel pipe filled with water shall be as given in the table below. "
              "Spans shall be reduced by 25 percent where concentrated loads such as valves are present within the span. "
              "6.1.2 Stainless steel pipe thinner than schedule 10S shall use 80 percent of the tabulated span.", "6.1 PIPE SUPPORT SPACING", "text")
OD = chunk(table(("NPS", "NB/DN", "OD in mm"), ("2", "50", "60.3"), ("4", "100", "114"), ("6", "150", "168")), "Pipe size")
OD_TOL = chunk(table(("NPS", "Carbon Steel", "Stainless Steel"), ("Up to 4", "0.4 mm", "0.7 mm"), ("Over 4 to 8", "1.6 mm", "1.3 mm")),
               "Tolerances for Outside Diameter")
WALL_TOL = chunk(table(("NPS", "Carbon Steel", "Stainless Steel"), ("Up to 4", "12.5 %", "11.5 %"), ("Over 4 to 8", "8.5 %", "7.5 %")),
                 "Tolerances for Wall Thickness")
ALL = [TANK, BOLT, SPAN, OD, OD_TOL, WALL_TOL]


@pytest.mark.parametrize("q,want", [
    ("What is the hydrostatic test hold time for a tank above 15 m diameter?", "48"),
    ("How many settlement points for a 20 m diameter tank?", "16"),
    ("What torque should I use for M20 bolts on a 300# flange?", "215"),
    ("Which lubricant is used for M27 bolts?", "Nickel"),
    ("What is the maximum span for 6 inch pipe?", "5.2"),
    ("What is the outside diameter of NPS 4 pipe?", "114"),
    ("What is the OD of DN 50 pipe?", "60.3"),
])
def test_code_answers_plain_lookups(q, want):
    assert g.direct_value(q, ALL)[0] == want


@pytest.mark.parametrize("q", """What is the hold time for a 20 m high tank?
What is the hold time for a 20 m long tank?
What is the hold time for a 20 ft diameter tank?
What is the hold time for a tank not above 15 m diameter?
What is the hold time after draining a 20 m diameter tank?
What is the pneumatic test hold time for a 20 m diameter tank?
What is the minimum span for 6 inch pipe?
What is the maximum span for 4 inch pipe with a valve?
What is the maximum span for 6 inch stainless steel pipe?
What is the maximum span for 6 inch pipe filled with gas?
What is the maximum span for 6 inch pipe and 8 inch pipe?
What is the maximum span for 5 inch pipe?
What is the maximum span for 6 mm pipe?
What is the maximum span for 6 inch schedule 80 pipe?
Torque for M20 bolts?
Torque for M20 bolts on a 600# flange?
Torque for M30 bolts, 300# flange?
Torque for M20 bolts except on a 300# flange?
Torque for M20 bolts on 150# and 300# flanges?
What is the breaking torque for M20 bolts, 300# flange?
Torque for M20 bolts, 300# flange, in ft-lb?
Is 190 Nm the torque for M20 bolts on a 300# flange?
What is the OD of NPS 24 pipe?
What is the OD of NPS 4 pipe at 300 C?
What is the OD of NPS 4 flange?
What is the minimum OD of NPS 4 pipe?
What is the inside diameter of NPS 4 pipe?
What is the wall thickness of NPS 6 pipe?""".splitlines())
def test_code_stays_silent_when_anything_is_unaccounted_for(q):
    assert g.direct_value(q, ALL) is None


def shown(answer, question, chunks):
    return not chat.verify(answer, chat._source_block(chunks, question) + "\n" + question, question)["withheld"]


@pytest.mark.parametrize("answer,ok", [("The tolerance is 8.5 % [2].", True), ("The tolerance is 7.5 % [2].", False),
                                       ("The tolerance is 1.6 mm [1].", False), ("The tolerance is 9 % [2].", False)])
def test_value_from_the_wrong_column_or_table_is_never_shown(answer, ok):
    assert shown(answer, "Wall thickness tolerance for NPS 6 carbon steel pipe?", [OD_TOL, WALL_TOL]) is ok


def test_right_answers_are_let_through():
    assert shown("The torque is 215 Nm for M20 bolts on a 300# flange [1].", "Torque for M20 bolts on a 300# flange?", [BOLT])
    assert shown("Hold for 48 hours. 16 settlement points are needed for tanks above 15 m [1].", "Hold time for a 20 m diameter tank?", [TANK])
    assert shown("The maximum span is 5.2 m [1].", "Maximum support span for 6 inch carbon steel pipe?", [SPAN, RULES])


@pytest.mark.parametrize("q,answer,ok", [
    ("Span for a 4 inch pipe with a valve in the span?", "The maximum span is 4.3 m [1].", False),
    ("Span for a 4 inch pipe with a valve in the span?", "4.3 m reduced by 25 percent gives 3.225 m [1].", True),
    ("Maximum span for 8 inch stainless steel pipe thinner than schedule 10S?", "The span is 5.8 m [1].", False),
    ("Maximum span for 8 inch stainless steel pipe thinner than schedule 10S?", "80 percent of 5.8 m is 4.64 m [1].", True)])
def test_a_rule_that_applies_must_be_used(q, answer, ok):
    assert shown(answer, q, [SPAN, RULES]) is ok


def test_unknown_grade_is_held_back():
    src = [chunk("Low temperature service uses A333 Gr 6.", "Materials", "text")]
    assert shown("Use A333 Gr 6 [1].", "Which grade below -29 C?", src)
    assert not shown("Use A335 Gr P11 [1].", "Which grade below -29 C?", src)


BASE = "What torque should I use for M20 bolts on a 300# flange?"


@pytest.mark.parametrize("q,before,want", [
    ("what about M24?", BASE, "What torque should I use for M24 bolts on a 300# flange?"),
    ("and for M24 on 150#?", BASE, "What torque should I use for M24 bolts on a 150# flange?"),
    ("and 8 inch?", "What is the maximum span for 4 inch pipe?", "What is the maximum span for 8 inch pipe?"),
    ("How about NPS 6", "What is the OD of NPS 4 pipe?", "What is the OD of NPS 6 pipe?"),
    ("what about 6 inch with a valve?", "What is the maximum span for 4 inch pipe?", None),
    ("and for smaller ones?", "What is the hold time for a tank above 15 m diameter?", None),
    ("what about the lubricant?", BASE, None),
    ("what about 10 m?", BASE, None)])
def test_followups_filled_in_by_code(q, before, want):
    assert g.followup(q, before)[0] == want


def test_ambiguous_followup_offers_choices():
    full, choices = g.followup("what about M27?", "What is the difference between M20 and M24 bolt torque?")
    assert full is None and len(choices) == 2 and all("M27" in c for c in choices)


def test_a_chain_of_followups():
    say = lambda *qs: [{"role": "user", "content": q} for q in qs]
    assert chat.understand("and 150#?", say(BASE, "what about M24?"))[0] == "What torque should I use for M24 bolts on a 150# flange?"
    assert chat.understand("and why is that?", say(BASE))[0] is None


def test_model_reads_only_what_it_needs():
    q = "Wall thickness tolerance for NPS 6 carbon steel pipe?"
    text, rows, _ = chat._lean_block([OD_TOL, WALL_TOL, BOLT, TANK], q)
    assert "Wall Thickness" in text and "Outside Diameter" not in text and "Other rows" not in text
    assert rows == [{"n": 2, "row": "NPS: Over 4 to 8; Carbon Steel: 8.5 %; Stainless Steel: 7.5 %"}]


def test_tolerance_must_be_given_whole():
    src = [chunk(table(("NPS", "Carbon Steel"), ("2", "±0.8 mm"), ("6", "+1.6 / -0.8 mm"), ("10", "+2.4 / -0.8 mm")), "Tolerances for OD")]
    q = "OD tolerance for NPS 6 pipe?"
    assert shown("It is +1.6 / -0.8 mm [1].", q, src)
    assert not shown("It is ±1.6 mm [1].", q, src)
    assert not shown("It is +1.6 mm [1].", q, src)
    assert shown("It is ±0.8 mm [1].", "OD tolerance for NPS 2 pipe?", src)


def test_no_row_for_the_combination_is_said_by_code():
    assert chat._lean_block([BOLT, SPAN], "Torque for M20 bolts on a 600# flange?")[2] == "Bolt size / Flange rating"
    assert chat._lean_block([OD, OD_TOL, BOLT], "What is the OD of NPS 24 pipe?")[2]
    assert not chat._lean_block([BOLT, SPAN], "Torque for M20 bolts on a 300# flange?")[2]


def test_height_is_not_diameter():
    assert g.other_dimension("Hold time for a tank 20 m high?", [TANK, BOLT]) == "high"
    assert g.other_dimension("Hold time for a tank of height 20 m?", [TANK, BOLT]) == "height"
    assert g.other_dimension("Hold time for a 20 m diameter tank?", [TANK, BOLT]) is None
    assert g.other_dimension("OD of a 6 m long NPS 4 pipe?", [OD, OD_TOL]) is None


def test_grade_from_another_material_is_held_back():
    src = [chunk(table(("Carbon steel Used up to 425 C", "Stainless steel Used for corrosive fluid", "Low alloy steel Used for temp > 425 C",
                        "Low temp carbon steel Used for temp < -29 C"), ("A106 Gr B", "A312 Gr TP304", "A335 Gr P11", "A333 Gr 6")), "Materials")]
    q = "Which standard is used for carbon steel pipe for high temperature service?"
    assert shown("A106 is used [1].", q, src) and not shown("A312 Gr TP304 is used [1].", q, src)


def test_a_rule_that_does_not_apply_is_neither_offered_nor_accepted():
    q = "What is the maximum support span for 6 inch carbon steel pipe?"
    assert "ARITHMETIC" not in chat._lean_block([SPAN, RULES], q)[0]
    assert not shown("The maximum support span is 3.9 meters [1].", q, [SPAN, RULES])
    assert shown("The maximum support span is 5.2 meters [1].", q, [SPAN, RULES])
    lean = chat._lean_block([SPAN, RULES], "Span for a 4 inch pipe with a valve?")[0]
    assert "= 3.225" in lean and "= 3.44" not in lean


def test_units_must_be_the_documents():
    q = "Span for a 4 inch pipe with a valve in the span?"
    assert not shown("The reduced span is 3.225 inches [1].", q, [SPAN, RULES])
    assert shown("The reduced span is 3.23 m [1].", q, [SPAN, RULES])
    assert not shown("The torque is 215 mm [1].", "Torque for M20 bolts on a 300# flange?", [BOLT]) 
    assert not shown("The OD is 114 inches [1].", "Outside diameter of NPS 4 pipe with paint?", [OD])
    assert shown("The OD is 114 mm for NPS 4, that is 4 inch pipe [1].", "Outside diameter of NPS 4 pipe with paint?", [OD])


def test_a_full_question_later_in_a_chat_needs_no_rewriting():
    assert g.stands_alone("What span should I use for a 4 inch pipe that has a valve in the span?")
    assert not g.stands_alone("Is that the maximum span for a 6 inch pipe?")
    assert not g.stands_alone("What lubricant should be used?")


def test_the_table_that_answers_ranks_first():
    q = "What span should I use for a 4-inch pipe that has a valve in the span?"
    rows = chat._lean_block([RULES, SPAN, OD, WALL_TOL], q)[1]
    assert [r["n"] for r in rows] == [2]


def test_a_printed_value_is_not_rounded():
    src = [chunk(table(("NPS", "Carbon steel"), ("1", "0.41 mm"), ("4", "0.82 mm")), "Tolerances for OD")]
    q = "OD tolerance for NPS 1 carbon steel pipe with paint?"
    assert shown("It is 0.41 mm [1].", q, src) and not shown("It is 0.4 mm [1].", q, src)


def test_the_thing_asked_for_must_be_in_the_library():
    texts = [BOLT["text"], SPAN["text"]]
    for q in ("Which gasket type goes on a 300# flange?", "What type of gasket goes on a 300# flange?"):
        assert g.not_covered(q, g.missing_terms(q, texts))
    q = "Which lubricant goes on M20 bolts?"
    assert not g.not_covered(q, g.missing_terms(q, texts))


def test_a_size_between_two_rows_is_not_guessed():
    assert chat._lean_block([RULES, SPAN], "Maximum support span for 3 inch pipe?")[2]


def test_a_temperature_beyond_the_last_column_is_not_answered():
    wool = chunk(table(("Pipe size (inch)", "Up to 200 C (mm)", "201 to 400 C (mm)"), ("Up to 2", "40", "60"), ("3 to 8", "50", "80")), "INSULATION THICKNESS")
    assert chat._lean_block([wool], "Mineral wool thickness for a 6 inch pipe at 450 C?")[2] == "450 C"
    assert not chat._lean_block([wool], "Mineral wool thickness for a 6 inch pipe at 300 C?")[2]


def test_a_long_conversation_still_fits_the_small_working_memory(monkeypatch):
    long = [{"role": r, "content": "word " * 700} for r in ("user", "assistant") * 3]
    chunks = [dict(RULES, text=("Pipe supports shall be checked. " * 200)[:6000], id=i, page=i) for i in range(1, 5)]
    monkeypatch.setattr(chat.store, "hybrid_search", lambda *a, **k: [dict(c) for c in chunks])
    monkeypatch.setattr(chat.ingest, "embed_query", lambda q: None)
    q = "How shall pipe supports be checked?"
    p = chat.prepare(long + [{"role": "user", "content": q}])
    assert len(p["system"]) + sum(len(m["content"]) for m in p["messages"]) <= chat.config.LOCAL_PROMPT_CHARS
    assert p["messages"][-1]["content"].endswith(q) and p["messages"][0]["role"] == "user"


@pytest.mark.parametrize("answer,ok", [("The OD tolerance is \u00b11%.", False), ("The OD tolerance is \u00b11% [1].", False),
                                       ("The OD tolerance is +1.6 / -0.8 mm [1].", True)])
def test_the_column_of_another_standard_is_held_back_even_when_the_text_has_the_same_number(answer, ok):
    """Seen on the real pipe guide: 1 % is the A53M column, and "1 mm per meter" in the text beside it excused the 1."""
    od = chunk(table(("NPS", "Carbon Steel ASTM A53M", "Carbon Steel ASTM A106M", "Stainless Steel ASTM A999M"),
                     ("Over 1\u00bd to 4", "\u00b11%", "\u00b10.8 mm", "\u00b10.8 mm"), ("Over 4 to 8", "\u00b11%", "+1.6 / -0.8 mm", "+1.6 / -0.8 mm")),
               "Tolerances for Outside Diameter Pipe")
    text = chunk("Straightness: the thumb rule is that 1 mm per meter is acceptable.", "Tolerances", "text")
    for name in ("ASTM A106M", "ASTM A106", "a106"):
        assert shown(answer, "OD tolerance for NPS 6 pipe as per " + name, [od, text]) is ok


# Made-up values in the layout of a real table: conditions in the size column, first row swapped as printed.
WALL = chunk(table(("NPS", "DN", "Carbon Steel ASTM A53M & 106M", "Stainless Steel ASTM A312M"),
                   ("6 to 65", "\u215bto 2 \u00bd", "-11.5% minimum", "+21.0 / - 11.5%"),
                   ("3 to 18, t/D \u2264 5%", "80 to 450, t/D \u2264 5%", "-11.5% minimum", "+23.5 / - 11.5%"),
                   ("3 to 18, t/D > 5%", "80 to 450, t/D > 5%", "-11.5% minimum", "+14.0 / - 11.5%"),
                   ("20 and over - welded", "500 and over - welded", "-11.5% minimum", "+16.5 / - 11.5%"),
                   ("20 and over - seamless, t/D \u2264 5%", "500 and over - seamless, t/D \u2264 5%", "-11.5% minimum", "+23.5 / - 11.5%"),
                   ("20 and over - seamless, t/D > 5%", "500 and over - seamless, t/D > 5%", "-11.5% minimum", "+14.0 / - 11.5%")),
             "Tolerances for Wall Thickness of Pipe")


@pytest.mark.parametrize("q,answer,ok", [
    ("Wall thickness tolerance for stainless steel pipe NPS 20 and over, welded", "It is +14.0 / - 11.5% [1].", False),
    ("Wall thickness tolerance for stainless steel pipe NPS 20 and over, welded", "It is +16.5 / - 11.5% [1].", True),
    ("Wall thickness tolerance for welded stainless steel pipe NPS 24", "It is +23.5 / - 11.5% [1].", False),
    ("Wall thickness tolerance for stainless steel pipe NPS 10", "It is +23.5 / - 11.5% [1].", False),  # t/D is not given
    ("Wall thickness tolerance for stainless steel pipe NPS 24, not welded", "It is +16.5 / - 11.5% [1].", False),
])
def test_a_row_with_a_condition_counts_only_when_the_question_states_it(q, answer, ok):
    assert shown(answer, q, [WALL]) is ok


def test_code_reads_the_row_whose_condition_is_stated_and_no_other():
    ask = lambda q: g.direct_value(q, [WALL])
    assert ask("Wall thickness tolerance for stainless steel pipe NPS 20 and over, welded")[0] == "+16.5 / - 11.5%"
    assert ask("Wall thickness tolerance for stainless steel pipe NPS 24") is None
    assert ask("Wall thickness tolerance for seamless stainless steel pipe NPS 24") is None
    assert ask("Wall thickness tolerance for stainless steel pipe NPS 24, not welded") is None


@pytest.mark.parametrize("q,answer,ok", [
    ("Which ASTM standard is used for carbon steel pipe?", "A53 Gr B is used [1].", False),
    ("Which ASTM standard is used for carbon steel pipe?", "A53 Gr B and A106 Gr B are used [1].", False),
    ("Which ASTM standard is used for carbon steel pipe?", "A53 Gr B, A106 Gr B and API 5L Gr B are used [1].", True),
    ("Is A106 used for carbon steel pipe?", "Yes, A106 Gr B is used [1].", True),
    ("Which ASTM standard is used for stainless steel pipe?", "A312 is used [1].", True),
    ("Which grade is used for low temp carbon steel pipe?", "A333 Gr 6 is used [1].", True),
])
def test_one_of_several_listed_standards_is_not_the_answer(q, answer, ok):
    mats = chunk(table(("Carbon steel", "Stainless steel", "Low temp carbon steel"),
                       ("A53 Gr B A106 Gr B API 5L Gr B", "A312 Gr TP304 A312 Gr TP316", "A333 Gr 6"),
                       ("Used up to 425 C", "Used for corrosive fluid", "Used below -29 C")), "Pipe material")
    assert shown(answer, q, [mats]) is ok


@pytest.mark.parametrize("answer,ok", [("The torque is 190 Nm [1].", False),
                                       ("The torque is 190 Nm on 150# and 215 Nm on 300# [1].", True)])
def test_one_of_several_rows_is_not_the_answer(answer, ok):
    assert shown(answer, "What torque should I use for M20 bolts?", [BOLT]) is ok


def test_a_followup_with_a_plain_size_drops_the_bound_of_the_question_before():
    """Seen while the landing page pictures were made: a 10 m tank was read as "above 10 m" and answered 24 hours."""
    full = g.followup("and for a 10 m tank?", "What is the hydrotest hold time for a tank above 15 m diameter?")[0]
    assert full == "What is the hydrotest hold time for a tank 10 m diameter?"
    assert g.direct_value(full, [TANK])[0] == "24"
    kept = g.followup("what about above 20 m?", "What is the hold time for a tank above 15 m diameter?")[0]
    assert kept == "What is the hold time for a tank above 20 m diameter?"


@pytest.mark.parametrize("q,answer,ok", [
    ("What is the hold time for a tank above 10 m diameter?", "The hold time is 24 hours [1].", False),
    ("What is the hold time for a tank above 10 m diameter?", "It is 24 hours up to 15 m and 48 hours above 15 m [1].", True),
    ("What is the hold time for a tank below 20 m diameter?", "The hold time is 48 hours [1].", False),
    ("What is the hold time for a tank above 15 m diameter?", "The hold time is 48 hours [1].", True),
    ("What is the hold time for a tank below 15 m diameter?", "The hold time is 24 hours [1].", True),
])
def test_an_open_ended_question_needs_every_row_it_reaches(q, answer, ok):
    assert shown(answer, q, [TANK]) is ok
    if not ok or "up to" in answer:  # more than one row: code never picks one of them
        assert g.direct_value(q, [TANK]) is None


@pytest.mark.parametrize("answer,ok", [("The hold time is 16 hours [1].", False), ("The hold time is 48 hours [1].", True),
                                       ("The hold time is 48 hours, with 16 settlement points [1].", True)])
def test_another_column_of_the_right_row_is_held_back(answer, ok):
    assert shown(answer, "What is the hold time for a 20 m diameter tank?", [TANK]) is ok


def test_one_value_is_not_enough_when_every_row_fits():
    """Found with random tables: the rows were only marked as alternatives when some other row was ruled out."""
    t = chunk(table(("Pipe size (inch)", "Hold time (h)"), ("20 and over - welded", "31"), ("20 and over - seamless", "47")), "Hold time")
    q = "What is the hold time for 24 inch pipe?"
    assert not shown("The hold time is 31 hours [1].", q, [t])
    assert shown("It is 31 hours for welded and 47 hours for seamless pipe [1].", q, [t])


# ---------- found in the review before release ----------
MERGED = chunk(table(("NPS", "Schedule", "Wall thickness (mm)"), ("4", "40", "6.02"), ("", "80", "8.56"), ("6", "40", "7.11")), "Pipe wall")
PWHT = chunk(table(("Thickness (mm)", "PWHT"), ("Up to 19", "Not required"), ("Above 19", "Required")), "PWHT")


def test_a_merged_size_belongs_to_the_rows_below_it():
    q = "What is the wall thickness of 4 inch pipe?"
    assert g.direct_value(q, [MERGED]) is None
    assert not shown("The wall thickness is 6.02 mm [1].", q, [MERGED])
    assert shown("It is 6.02 mm for schedule 40 and 8.56 mm for schedule 80 [1].", q, [MERGED])


def test_a_merged_size_at_the_end_of_a_part_is_left_to_the_model():
    part = chunk(table(("NPS", "Schedule", "Wall thickness (mm)"), ("4", "40", "6.02"), ("", "80", "8.56"), ("6", "40", "7.11")), "Pipe wall")
    assert g.direct_value("What is the wall thickness of 6 inch pipe?", [part]) is None


def test_what_the_question_left_out_is_shown_with_the_value():
    assert "300#" in g.direct_value("What is the torque for M24 bolts?", [BOLT])[2]
    frp = chunk(table(("Pipe size (inch)", "Maximum span (m)"), ("2", "3.0"), ("4", "3.4")), "SPANS FOR FRP PIPE")
    assert "FRP" in g.direct_value("What is the maximum span for 4 inch pipe?", [frp])[2]


@pytest.mark.parametrize("answer,q,src,ok", [
    ("PWHT is not required [1].", "Is PWHT required for 25 mm thickness?", PWHT, False),
    ("PWHT isn't required [1].", "Is PWHT required for 25 mm thickness?", PWHT, False),
    ("Yes, PWHT is required [1].", "Is PWHT required for 25 mm thickness?", PWHT, True),
    ("PWHT is required [1].", "Is PWHT required for 12 mm thickness?", PWHT, False),
    ("PWHT is not required [1].", "Is PWHT required for 12 mm thickness?", PWHT, True),
    ("Hold for twenty-four hours [1].", "Hold time for a 20 m diameter tank?", TANK, False),
    ("Hold for forty-eight hours [1].", "Hold time for a 20 m diameter tank?", TANK, True),
    ("Use molybdenum lubricant [1].", "Which lubricant for M27 bolts?", BOLT, False),
    ("Use nickel anti-seize [1].", "Which lubricant for M27 bolts?", BOLT, True)])
def test_wrong_answers_in_words_are_held_back(answer, q, src, ok):
    assert shown(answer, q, [src]) is ok


def test_a_numbered_reference_list_does_not_stop_the_answer():
    refs = chunk("Reference list\n\n[1] ASME B31.3 Process piping\n\n[2] API 650 Welded tanks", "References", "text")
    assert "API 650" in chat._lean_block([refs], "Which code covers process piping?")[0]


def test_long_tables_fit_the_pc_model():
    big = table(("Tag", "Size (mm)", "Flow (m3/h)", "Weight (kg)"), *[("P-%d" % i, str(1000 + i), str(2000 + i), str(3000 + i)) for i in range(120)])
    src = "[1] a - Page 1\n" + big + "\n\n[2] b - Page 2\nShort text."
    out = g.shorten(src, 900)
    assert g.tokens(out) <= 900 and "[2] b" in out and "Short text." in out


def test_blank_cells_in_a_spreadsheet_are_filled_from_the_row_above(tmp_path):
    import openpyxl
    from server import ingest
    wb = openpyxl.Workbook()
    for r in [("NPS", "Schedule", "Wall"), (4, 40, 6.02), (None, 80, 8.56), (6, 40, 7.11)]:
        wb.active.append(r)
    wb.save(tmp_path / "a.xlsx")
    assert "| 4 | 80 | 8.56 |" in ingest.parse_xlsx(tmp_path / "a.xlsx")[1][0]["text"]


def test_one_word_is_not_enough_when_several_rows_fit():
    t = chunk(table(("NPS", "Schedule", "Coating"), ("6", "SCH 40", "zinc"), ("8", "SCH 10", "rubber"), ("", "SCH 20", "bitumen")), "Coating")
    q = "Which coating for NPS 8 pipe?"
    assert not shown("Use rubber coating [1].", q, [t])
    assert shown("Rubber for SCH 10 and bitumen for SCH 20 [1].", q, [t])


def test_a_line_break_in_a_question_does_not_stop_it():
    q, prior = chat._normalize([{"role": "user", "content": "span for 4 inch pipe?"}, {"role": "assistant", "content": "3.4 m [1]"},
                                {"role": "user", "content": "and for\n6 inch\x00 pipe?"}])
    assert q == "and for 6 inch pipe?" and chat.understand(q, prior)[0]


def test_a_lone_mark_as_a_follow_up_does_not_stop_the_app():
    assert g.followup("?", "span for 4 inch pipe?") == (None, [])


def test_the_schedule_is_shown_even_when_it_is_a_bare_number():
    t = chunk(table(("NPS", "Schedule", "Wall thickness (mm)"), ("4", "40", "6.02"), ("6", "40", "7.11")), "Pipe wall")
    assert "Schedule: 40" in g.direct_value("What is the wall thickness of 4 inch pipe?", [t])[2]


# ---------- second review: signs, units, schedules, grades, sides, revisions ----------
MATERIAL = chunk(table(("Design temperature (C)", "Material grade"), ("-46 to -30", "A333 Gr 6"), ("-29 to 200", "A106 Gr B"), ("201 to 400", "A335 P11")), "Material selection")
STRESS = chunk(table(("Temperature (C)", "Allowable stress (MPa)"), ("100", "138"), ("200", "129"), ("300", "118")), "Allowable stress")
SHELL = chunk(table(("Tank diameter (m)", "Shell thickness (mm)"), ("Up to 15", "5"), ("Over 15 to 36", "6"), ("Over 36 to 60", "8")), "Shell")
SCHED = chunk(table(("NPS", "Schedule", "Wall thickness (mm)"), ("4", "40", "6.02"), ("6", "40", "7.11"), ("6", "80", "10.97"), ("8", "40", "8.18")), "Pipe wall")
CLASSES = chunk(table(("Bolt size", "Class", "Torque (Nm)"), ("M20", "150", "190"), ("M20", "300", "215"), ("M24", "300", "370")), "Torque")
STUDS = chunk(table(("Service", "Stud", "Gasket"), ("Low temperature", "A320 L7", "SS316"), ("Normal", "A193 B7", "CS"), ("High temperature", "A193 B16", "SS321")), "Studs")
SIDES = chunk(table(("Bolt size", "Minimum torque (Nm)", "Maximum torque (Nm)"), ("M20", "180", "215"), ("M24", "300", "370")), "Torque")
RATING = chunk(table(("Temperature (C)", "Class 150 (bar)", "Class 300 (bar)"), ("100", "17.7", "46.6"), ("200", "13.8", "43.8")), "Pressure rating")
SERVICE = chunk(table(("Service", "Hold time (h)"), ("Water", "2"), ("Sour gas", "6"), ("Steam", "4")), "Hold time")


@pytest.mark.parametrize("minus", ["-40 C", "\u221240 C", "- 40 C", "\u201340 \u00b0C", "-40 deg C", "minus 40 C"])
def test_every_way_of_writing_minus(minus):
    q = "Which material grade at %s?" % minus
    assert (g.direct_value(q, [MATERIAL]) or ["A333 Gr 6"])[0] == "A333 Gr 6"
    assert shown("Use A333 Gr 6 [1].", q, [MATERIAL])
    assert not shown("Use A106 Gr B [1].", q, [MATERIAL])


def test_a_follow_up_keeps_the_sign():
    assert g.followup("what about -40 C?", "Which material grade at 50 C?")[0] == "Which material grade at -40 C?"
    assert g.followup("what about 50 C?", "Which material grade at -40 C?")[0] == "Which material grade at 50 C?"


@pytest.mark.parametrize("q,src,wrong", [
    ("What is the allowable stress at temperature 200 F?", STRESS, "129 MPa"), ("Allowable stress at 200 deg F?", STRESS, "129 MPa"),
    ("Allowable stress at 200 degrees Fahrenheit?", STRESS, "129 MPa"), ("Shell thickness for tank diameter 50 ft?", SHELL, "8 mm")])
def test_a_value_in_another_unit_is_not_looked_up(q, src, wrong):
    assert g.direct_value(q, [src]) is None
    assert not shown("It is %s [1]." % wrong, q, [src])


@pytest.mark.parametrize("answer,q,src,ok", [
    ("It is 129 MPa [1].", "Allowable stress at 200 deg C?", STRESS, True),
    ("It is 6.02 mm [1].", "What is the wall thickness of 4 inch schedule 80 pipe?", SCHED, False),
    ("It is 10.97 mm [1].", "What is the wall thickness of 6 inch schedule 80 pipe?", SCHED, True),
    ("It is 10.97 mm [1].", "What is the wall thickness of 6 inch SCH80 pipe?", SCHED, True),
    ("It is 7.11 mm [1].", "What is the wall thickness of 6 inch sch 80 pipe?", SCHED, False),
    ("The torque is 370 Nm [1].", "Torque for M24 bolts on class 150 flange?", CLASSES, False),
    ("The torque is 215 Nm [1].", "Torque for M20 bolts on class 300 flange?", CLASSES, True),
    ("The torque is 215 Nm [1].", "Torque for M20 bolts on a class 300 flange?", BOLT, True),
    ("The torque is 190 Nm [1].", "Torque for M20 bolts on a class 300 flange?", BOLT, False),
    ("Use A320 L7 studs [1].", "Which stud for high temperature service?", STUDS, False),
    ("Use A193 B16 studs [1].", "Which stud for high temperature service?", STUDS, True),
    ("It is 180 Nm [1].", "What is the maximum torque for M20 bolts?", SIDES, False),
    ("It is 215 Nm [1].", "What is the maximum torque for M20 bolts?", SIDES, True),
    ("It is 17.7 bar [1].", "Pressure rating of class 300 flange at 100 C?", RATING, False),
    ("It is 46.6 bar [1].", "Pressure rating of class 300 flange at 100 C?", RATING, True),
    ("It is 2 hours [1].", "Hold time for all services except water?", SERVICE, False),
    ("It is 6 hours [1].", "Hold time for sour gas service?", SERVICE, True)])
def test_units_schedules_grades_and_sides(answer, q, src, ok):
    assert shown(answer, q, [src]) is ok


def test_two_revisions_that_disagree():
    q = "What is the maximum span for 6 inch pipe?"
    old = chunk(table(("Pipe size (inch)", "Maximum span (m)"), ("4", "4.3"), ("6", "5.2")), "Spans")
    new = chunk(table(("NPS", "Max. span (m)"), ("4", "4.0"), ("6", "4.9")), "Spans")
    same = chunk(table(("Pipe size (inch)", "Maximum span (m)"), ("4", "4.0"), ("6", "4.9")), "Spans")
    assert g.direct_value(q, [old, new]) is None and g.direct_value(q, [new, old]) is None
    assert not shown("It is 5.2 m [1].", q, [old, same])
    assert shown("It is 5.2 m in one and 4.9 m in the other [1][2].", q, [old, same])


def test_minutes_are_not_a_minimum():
    t = chunk(table(("Service", "Hold time (min)"), ("Water", "30"), ("Steam", "10")), "Hold")
    assert g.direct_value("What is the minimum hold time for water service?", [t]) is None


def test_the_value_of_another_material_is_not_shown_as_a_condition():
    t = chunk(table(("NPS", "Carbon steel", "Stainless steel"), ("Up to 4", "0.82 mm", "0.77 mm"), ("Over 4 to 8", "1.62 mm", "1.35 mm")), "Outside diameter tolerance")
    hit = g.direct_value("Outside diameter tolerance for NPS 6 stainless steel pipe?", [t])
    assert hit[0] == "1.35 mm" and "1.62" not in hit[2]


# ---------- third review ----------
BANDS = chunk(table(("Temperature (C)", "Allowable stress (MPa)"), ("Up to 100", "138"), ("101 to 200", "129"), ("201 to 300", "118")), "Allowable stress")
ENDS = chunk(table(("Temperature", "Allowable stress (MPa)"), ("-29 C to 100 C", "138"), ("101 C to 200 C", "129"), ("201 C - 300 C", "118")), "Allowable stress")
LOCATION = chunk(table(("Location class", "Design factor"), ("1", "0.72"), ("2", "0.60"), ("3", "0.50"), ("4", "0.40")), "Design factor")
RATED = chunk(table(("Bolt size", "Flange rating", "Torque (Nm)"), ("M20", "150", "190"), ("M20", "300", "215"), ("M24", "300", "370")), "Torque")
RATED2 = chunk(table(("Bolt size", "Flange rating", "Torque (Nm)"), ("M20", "150", "190"), ("M24", "300", "370")), "Torque")
PIPES = chunk(table(("NPS", "DN", "OD (mm)", "Weight (kg/m)"), ("4", "100", "114.3", "16.07"), ("6", "150", "168.3", "28.26"), ("8", "200", "219.1", "42.55")), "Pipe dimensions")
ODD = chunk(table(("Item", "Kv", "Allowable force (N)"), ("a", "150", "1000"), ("b", "300", "2000")), "Nozzles")


@pytest.mark.parametrize("answer,q,src,ok", [
    ("It is 138 MPa [1].", "Allowable stress - 200 C?", BANDS, False),
    ("It is 129 MPa [1].", "Allowable stress at 200 C?", BANDS, True),
    ("It is 8 mm [1].", "Shell thickness for tank diameter 40 m?", SHELL, True),
    ("It is 6 mm [1].", "Shell thickness for tank diameter 40000 mm?", SHELL, False),
    ("The design factor is 0.72 [1].", "What is the design factor for location class 2?", LOCATION, False),
    ("The design factor is 0.60 [1].", "What is the design factor for location class 2?", LOCATION, True),
    ("Hold for 48 hours [1].", "Hold time for tank diameter not exceeding 15 m?", TANK, False),
    ("Hold for 24 hours [1].", "Hold time for tank diameter not exceeding 15 m?", TANK, True),
    ("Hold for 24 hours [1].", "Hold time for a tank not more than 15 m diameter?", TANK, True),
    ("PWHT is required [1].", "Is PWHT required for thickness not exceeding 19 mm?", PWHT, False),
    ("It is 190 Nm [1].", "Torque for M20 bolts on class 300 flange?", RATED2, False),
    ("It is 190 Nm [1].", "Torque for M20 bolts on class 300 flange?", RATED, False),
    ("It is 215 Nm [1].", "Torque for M20 bolts on class 300 flange?", RATED, True),
    ("It is 215 Nm [1].", "Torque for M20 bolts on 300# flange?", RATED, True),
    ("It is 138 MPa [1].", "Allowable stress at 150 C?", ENDS, False),
    ("It is 129 MPa [1].", "Allowable stress at 150 C?", ENDS, True),
    ("It is 118 MPa [1].", "Allowable stress at 250 C?", ENDS, True),
    ("It is 180 Nm [1].", "Highest torque for M20 bolts?", SIDES, False),
    ("It is 28.26 kg/m [1].", "Weight of 100 mm pipe?", PIPES, False),
    ("It is NPS 4 [1].", "What is the NPS of pipe with OD 168.3 mm?", PIPES, False),
    ("It is NPS 6 [1].", "What is the NPS of pipe with OD 168.3 mm?", PIPES, True),
    ("It is 114.3 mm [1].", "What is the OD of DN 100 pipe?", PIPES, True),
    ("It is 1000 N [1].", "Allowable force for class 300 nozzle?", ODD, False)])
def test_every_number_of_the_question_must_fit_the_row(answer, q, src, ok):
    assert shown(answer, q, [src]) is ok


def test_code_does_not_guess_a_sign():
    assert g.direct_value("Allowable stress - 200 C?", [BANDS]) is None
    assert g.direct_value("What is the design factor for location class 2?", [LOCATION])[0] == "0.60"


def test_a_percent_rule_needs_its_condition():
    rule = chunk("Spans shall be reduced by 25 percent where valves are present within the span. Supports shall be located near valves.", "6.1 PIPE SUPPORT SPACING", "text")
    q = "What is the maximum support span for 6 inch pipe?"
    span = chunk(table(("Pipe size (inch)", "Maximum span (m)"), ("4", "4.3"), ("6", "5.2")), "6.1 PIPE SUPPORT SPACING")
    assert shown("It is 5.2 m [1].", q, [span, rule])
    assert not shown("It is 3.9 m [1].", q, [span, rule])
    rule = chunk("Spans shall be reduced by 25 percent where valves are present within the span.", "6.1 PIPE SUPPORT SPACING", "text")
    assert shown("It is 3.9 m [1].", "What is the maximum support span for 6 inch pipe with a valve?", [span, rule])


# ---------- fourth review: the column, the document and the passage ----------
def doc(name, md, heading, kind="table"):
    return dict(chunk(md, heading, kind), name=name)


HOT = chunk(table(("Material", "Stress at 100 C (MPa)", "Stress at 200 C (MPa)"), ("A106 Gr B", "138", "130"), ("A312 TP304", "115", "90")), "Allowable stress")
HOT2 = chunk(table(("Material", "Up to 38 C (MPa)", "100 C (MPa)", "200 C (MPa)"), ("A106 Gr B", "138", "136", "130"), ("A312 TP304", "139", "115", "90")), "Allowable stress")
BOLTS = chunk(table(("NPS", "Class", "Number of bolts"), ("8", "150", "8"), ("8", "300", "12")), "Flange bolting")
BEND = chunk(table(("Pipe size (mm)", "Bend radius (mm)", "Straight length (mm)"), ("50", "75", "100"), ("80", "120", "150"), ("100", "150", "200")), "Bend dimensions")
SIDEWAYS = chunk(table(("Rating", "150", "300", "600"), ("Allowable force (N)", "1000", "2000", "3000"), ("Allowable moment (Nm)", "500", "700", "900")), "Nozzles")
WALLS = chunk(table(("NPS", "40", "80", "160"), ("4", "6.02", "8.56", "13.49"), ("6", "7.11", "10.97", "18.26")), "Wall thickness by schedule (mm)")
PRESS = chunk(table(("Test pressure (bar)", "Hold time (min)"), ("Up to 10", "30"), ("Over 10", "60")), "Hold time")
TEXT = chunk("The hold time for above ground lines shall be 30 minutes. The hold time for buried lines shall be 24 hours.", "Hydrotest", "text")
CS_SPAN = doc("CS piping standard", table(("NPS", "Maximum span (m)"), ("4", "4.3"), ("6", "5.2")), "Pipe support spacing")
GRP_SPAN = doc("GRP piping standard", table(("NPS", "Maximum span (m)"), ("4", "2.1"), ("6", "2.6")), "Pipe support spacing")
TWICE = chunk(table(("Pipe size (inch)", "Maximum span (m)", "Maximum span (m)"), ("4", "4.3", "3.1"), ("6", "5.2", "3.9")), "Spans")


@pytest.mark.parametrize("answer,q,src,ok", [
    ("It is 138 MPa [1].", "Allowable stress of A106 Gr B at 200 C?", [HOT], False),
    ("It is 130 MPa [1].", "Allowable stress of A106 Gr B at 200 C?", [HOT], True),
    ("It is 138 MPa [1].", "Allowable stress of A106 Gr B at 200 C?", [HOT2], False),
    ("It is 130 MPa [1].", "Allowable stress of A106 Gr B at 200 C?", [HOT2], True),
    ("8 bolts are needed [1].", "How many bolts for an 8 inch class 300 flange?", [BOLTS], False),
    ("12 bolts are needed [1].", "How many bolts for an 8 inch class 300 flange?", [BOLTS], True),
    ("It is 150 mm [1].", "Straight length for 100 mm pipe?", [BEND], False),
    ("It is 200 mm [1].", "Straight length for 100 mm pipe?", [BEND], True),
    ("It is 1000 N [1].", "Allowable force for class 300 nozzle?", [SIDEWAYS], False),
    ("It is 6.02 mm [1].", "Wall thickness of 4 inch sch 80 pipe?", [WALLS], False),
    ("It is 8.56 mm [1].", "Wall thickness of 4 inch sch 80 pipe?", [WALLS], True),
    ("Hold for 30 minutes [1].", "Hold time at 20 barg?", [PRESS], False),
    ("Hold for 60 minutes [1].", "Hold time at 20 barg?", [PRESS], True),
    ("Hold for 30 minutes [1].", "Hold time for buried lines?", [TEXT], False),
    ("Hold for 24 hours [1].", "Hold time for buried lines?", [TEXT], True),
    ("It is 5.2 m [1].", "Maximum span for 6 inch GRP pipe?", [CS_SPAN, GRP_SPAN], False),
    ("It is 5.2 m [2].", "Maximum span for 6 inch GRP pipe?", [GRP_SPAN, CS_SPAN], False),
    ("It is 2.6 m [2].", "Maximum span for 6 inch GRP pipe?", [CS_SPAN, GRP_SPAN], True),
    ("It is 3.9 m [1].", "Maximum span for 6 inch pipe?", [TWICE], False),
    ("It is 5.2 m [1].", "I have 2 lines of 6 inch pipe, what is the maximum span?", [SPAN], None)])
def test_the_column_document_and_passage(answer, q, src, ok):
    assert ok is None or shown(answer, q, src) is ok


def test_two_sizes_in_one_question_are_not_mixed_up():
    q = "What is the torque for M20 and M24 bolts?"
    t = chunk(table(("Bolt size", "Torque (Nm)"), ("M16", "110"), ("M20", "215"), ("M24", "370")), "Torque")
    assert not shown("The torque is 370 Nm for M20 and 215 Nm for M24 [1].", q, [t])
    assert shown("The torque is 215 Nm for M20 and 370 Nm for M24 [1].", q, [t])


def test_uninsulated_is_not_insulated():
    t = chunk(table(("Surface", "DFT (microns)"), ("Insulated", "150"), ("Bare", "250")), "Painting")
    assert not shown("The DFT is 150 microns [1].", "DFT for uninsulated surface?", [t])


GASKET = chunk(table(("Flange class", "Service", "Gasket type", "Thickness (mm)"), ("150", "Water", "Rubber", "3.0"), ("150", "Hydrocarbon", "Spiral wound", "4.5"),
                     ("300", "Hydrocarbon", "Spiral wound", "4.5"), ("600", "Steam", "Ring joint", "8.0")), "Gasket selection")
SPLIT = [chunk(table(("NPS", "Schedule", "Wall thickness (mm)"), ("4", "40", "6.02"), ("6", "40", "7.11")), "Table 5 Pipe wall"),
         chunk(table(("NPS", "Schedule", "Wall thickness (mm)"), ("6", "80", "10.97"), ("8", "40", "8.18")), "Table 5 (continued)")]
ELBOW = chunk(table(("NPS", "Long radius 90 deg (mm)", "Short radius 90 deg (mm)"), ("4", "152", "102"), ("6", "229", "152")), "Elbows")
ROAD = chunk(table(("Location", "Headroom (m)", "Width (m)"), ("Main road", "6.0", "8.0"), ("Secondary road", "5.0", "6.0")), "Clearances")
FLUSH = chunk("Lines shall be flushed with water at a velocity of at least 3 m/s for 15 minutes. Chloride content shall not exceed 50 ppm.", "Flushing", "text")
PAINT = chunk(table(("Surface", "DFT (micron)"), ("Insulated", "150"), ("Non-insulated", "250")), "Painting")


@pytest.mark.parametrize("answer,q,src,ok", [
    ("Use a rubber gasket [1].", "Which gasket type for class 150 water service?", [GASKET], True),
    ("Use a spiral wound gasket [1].", "Which gasket type for class 150 water service?", [GASKET], False),
    ("It is 4.5 mm [1].", "Gasket thickness for class 150 hydrocarbon service?", [GASKET], True),
    ("It is 3.0 mm [1].", "Gasket thickness for class 150 hydrocarbon service?", [GASKET], False),
    ("It is 7.11 mm [1].", "What is the wall thickness of 6 inch pipe?", SPLIT, False),
    ("It is 7.11 mm for schedule 40 and 10.97 mm for schedule 80 [1][2].", "What is the wall thickness of 6 inch pipe?", SPLIT, True),
    ("It is 10.97 mm [2].", "What is the wall thickness of 6 inch sch 80 pipe?", SPLIT, True),
    ("It is 102 mm [1].", "Long radius elbow dimension for 4 inch pipe?", [ELBOW], False),
    ("It is 152 mm [1].", "Long radius elbow dimension for 4 inch pipe?", [ELBOW], True),
    ("It is 5.0 m [1].", "How wide should a secondary road be?", [ROAD], False),
    ("It is 6.0 m [1].", "How wide should a secondary road be?", [ROAD], True),
    ("Flush for 50 minutes [1].", "How long should lines be flushed?", [FLUSH], False),
    ("Flush for 15 minutes [1].", "How long should lines be flushed?", [FLUSH], True),
    ("It is 150 microns [1].", "DFT for uninsulated surface?", [PAINT], False)])
def test_leftovers_of_the_last_review(answer, q, src, ok):
    assert shown(answer, q, src) is ok


def test_both_ends_of_a_range_have_its_unit():
    t = chunk("Coating shall not be applied when relative humidity is above 85 percent. Surface profile shall be 40 to 75 microns.", "Coating", "text")
    assert not shown("It is 40 percent [1].", "Maximum relative humidity for coating?", [t])
    assert shown("It is 85 percent [1].", "Maximum relative humidity for coating?", [t])
    assert shown("It is 40 to 75 microns [1].", "What surface profile is required?", [t])


VAGUE_HOLD = chunk(table(("Tank diameter (m)", "Hold time (h)", "Settlement points"), ("Up to 15", "24", "8"), ("Above 15", "48", "16")), "5.3 HYDROSTATIC TESTING")
VAGUE_SPAN = chunk(table(("Pipe size (inch)", "Span (m)"), ("4", "4.3"), ("6", "5.2")), "Pipe support spacing")
VAGUE_MAXSPAN = chunk(table(("Pipe size (inch)", "Maximum span (m)"), ("4", "4.3"), ("6", "5.2")), "Pipe support spacing")
VAGUE_GUIDE = chunk("Vertical pipe runs shall be guided at intervals not exceeding 6 m. The first guide shall be within 1.5 m of the top elbow. "
              "The test pressure shall be held for 2 hours.", "Guides", "text")
VAGUE_HUMID = chunk("Coating shall not be applied when relative humidity is above 85 percent. Water temperature shall not be less than 5 C.", "Coating", "text")


@pytest.mark.parametrize("answer,q,src,ok", [
    ("For smaller tanks, the hydrotest hold time is typically less than 48 hours [1].",
     "What is the hydrotest hold time for a tank above 15 m diameter and what about smaller ones?", VAGUE_HOLD, False),
    ("The hold time is more than 48 hours [1].", "Hydrotest hold time for a tank above 15 m diameter?", VAGUE_HOLD, False),
    ("The hold time is up to 24 hours [1].", "Hydrotest hold time for a tank up to 15 m diameter?", VAGUE_HOLD, False),
    ("The hold time is not more than 24 hours [1].", "Hydrotest hold time for a 10 m tank?", VAGUE_HOLD, False),
    ("The hold time is about 24 hours [1].", "Hydrotest hold time for a 10 m tank?", VAGUE_HOLD, False),
    ("The hold time is 24 hours or more [1].", "Hydrotest hold time for a 10 m tank?", VAGUE_HOLD, False),
    ("The hold time is 24 hours for tanks up to 15 m [1].", "Hydrotest hold time for a 10 m tank?", VAGUE_HOLD, True),
    ("For a tank above 15 m diameter the hold time is 48 hours [1].", "Hydrotest hold time for a tank above 15 m diameter?", VAGUE_HOLD, True),
    ("There are 8 settlement points around the tank shell [1].", "How many settlement points for a 10 m tank?", VAGUE_HOLD, True),
    ("The span is less than 5.2 m [1].", "Support span for 6 inch pipe?", VAGUE_SPAN, False),
    ("The span is 5.2 m [1].", "Support span for 6 inch pipe?", VAGUE_SPAN, True),
    ("The span is up to 5.2 m [1].", "Maximum support span for 6 inch pipe?", VAGUE_SPAN, True),
    ("The span is up to 5.2 m [1].", "Support span for 6 inch pipe?", VAGUE_MAXSPAN, True),
    ("The span is at least 5.2 m [1].", "Support span for 6 inch pipe?", VAGUE_MAXSPAN, False),
    ("Guide it at intervals not exceeding 6 m [1].", "How often are vertical runs guided?", VAGUE_GUIDE, True),
    ("Guide it every 6 m at most [1].", "How often are vertical runs guided?", VAGUE_GUIDE, True),
    ("Guide it at intervals of at least 6 m [1].", "How often are vertical runs guided?", VAGUE_GUIDE, False),
    ("It must be within 1.5 m of the top elbow [1].", "Where is the first guide placed?", VAGUE_GUIDE, True),
    ("Hold the pressure for less than 2 hours [1].", "How long is the test pressure held?", VAGUE_GUIDE, False),
    ("Hold the pressure for 2 hours [1].", "How long is the test pressure held?", VAGUE_GUIDE, True),
    ("Humidity must be below 85 percent [1].", "What humidity is allowed for coating?", VAGUE_HUMID, True),
    ("Water must be at least 5 C [1].", "What water temperature is needed?", VAGUE_HUMID, True)])
def test_exact_values_are_never_blurred(answer, q, src, ok):
    assert shown(answer, q, [src]) is ok
