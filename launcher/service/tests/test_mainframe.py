from decimal import Decimal

import pytest

from service.mainframe import Layout, outline

COPYBOOK = """
000100 01  ORDER-RECORD.
000200*    One order as the old system keeps it.
000300     05  ORDER-NO        PIC 9(5).
000400     05  CUSTOMER        PIC X(10).
000500     05  AMOUNT          PIC S9(7)V99 COMP-3.
000600     05  PIECES          PIC S9(4) COMP.
000700     05  CHANGE-BY       PIC S9(3).
000800     05  STATE           PIC X.
000900         88  SHIPPED     VALUE 'S'.
001000     05  DAY-OLD         PIC X(8).
001100     05  DAY-NEW REDEFINES DAY-OLD PIC 9(8).
001200     05  FILLER          PIC X(2).
001300     05  NOTE OCCURS 2 TIMES.
001400         10  CODE-NO     PIC 99.
"""


def record(amount="0012345D", change="F1F2D3"):
    return "00042".encode("cp037") + "LUMEN     ".encode("cp037") + bytes.fromhex("0" * (10 - len(amount)) + amount) + (-7).to_bytes(2, "big", signed=True) + bytes.fromhex(change) + "S20270104  0709".encode("cp037")


def test_packed_binary_and_signed_numbers_come_out_right():
    layout = Layout(COPYBOOK)
    assert layout.size == 5 + 10 + 5 + 2 + 3 + 1 + 8 + 2 + 4 and layout.skipped == ["DAY-NEW"]
    assert list(layout.rows(record() * 2))[1] == {"ORDER-NO": 42, "CUSTOMER": "LUMEN", "AMOUNT": Decimal("-123.45"), "PIECES": -7, "CHANGE-BY": -123, "STATE": "S", "DAY-OLD": "20270104", "CODE-NO-1": 7, "CODE-NO-2": 9}


def test_a_broken_number_is_never_guessed():
    layout = Layout(COPYBOOK)
    with pytest.raises(ValueError, match="AMOUNT holds no number"):
        layout.read(record(amount="4040404040"))
    with pytest.raises(ValueError, match="sent as text"):
        list(layout.rows(record()[:-1]))
    with pytest.raises(ValueError, match="can't read"):
        Layout("01 R.\n 05 A OCCURS 1 TO 5 TIMES DEPENDING ON N PIC X.")


def test_an_outline_names_what_nobody_calls():
    said = outline("""
       IDENTIFICATION DIVISION.
       PROGRAM-ID. BILLING.
           SELECT ORDERS ASSIGN TO ORDDD.
           COPY ORDREC.
       PROCEDURE DIVISION.
       MAIN-STEP.
           PERFORM READ-ONE THRU READ-END.
           CALL 'TAXCALC' USING AMOUNT.
           DISPLAY 'PERFORM OLD-RATE NOW'.
           STOP RUN.
       READ-ONE.
           READ ORDERS.
       READ-CHECK.
           EXEC SQL SELECT 1 END-EXEC.
       READ-END.
           EXIT.
       OLD-RATE.
           MOVE 1 TO X.
    """)
    assert (said["program"], said["calls"], said["files"], said["copybooks"], said["database"]) == ("BILLING", ["TAXCALC"], ["ORDERS"], ["ORDREC"], {"SQL": 1})
    assert said["steps"] == ["MAIN-STEP", "READ-ONE", "READ-CHECK", "READ-END", "OLD-RATE"] and said["unused"] == ["OLD-RATE"]
