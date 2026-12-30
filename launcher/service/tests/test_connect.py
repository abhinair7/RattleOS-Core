import pytest

from service import connect
from stand_in import system


def test_all_pages_come_and_none_twice():
    with system([(200, {}, {"rows": [{"n": 1}, {"n": 2}], "links": {"next": "/list?page=2"}}), (429, {"Retry-After": "0"}, {}), (200, {}, {"rows": [{"n": 3}], "links": {"next": "/list?page=2"}})]) as (address, asked):
        assert [r["n"] for r in connect.System(address).pages("list", "rows", "links.next")] == [1, 2, 3]
        assert len(asked) == 3


def test_a_change_is_sent_again_only_with_a_key():
    with system(lambda n: (503, {"Retry-After": "0"}, {}) if n < 3 else (200, {}, {"ok": True})) as (address, asked):
        with pytest.raises(connect.Refused):
            connect.System(address).call("POST", "pay", {"amount": 5})
        assert len(asked) == 1
        assert connect.System(address).call("POST", "pay", {"amount": 5}, key="order-7") == {"ok": True}
        assert [a[2].get("Idempotency-Key") for a in asked[1:]] == ["order-7", "order-7"]


def test_the_key_never_goes_to_another_system():
    with system([(200, {}, {"rows": [], "next": "http://evil.example/steal"})]) as (address, _):
        with pytest.raises(connect.Refused, match="another system"):
            list(connect.System(address, {"Authorization": "Bearer x"}).pages("list", "rows", "next"))


def test_graphql_says_when_it_failed():
    with system([(200, {}, {"errors": [{"message": "no such field"}]}), (200, {}, {"data": {"a": 1}})]) as (address, _):
        with pytest.raises(connect.Refused, match="no such field"):
            connect.System(address).graphql("{ b }")
        assert connect.System(address).graphql("{ a }") == {"a": 1}


def test_a_shape_shows_no_data():
    said = connect.shape([{"id": 1, "mail": "ana@tern.example", "tags": ["x"]}, {"id": 2, "mail": "", "who": {"name": "Ana"}}])
    assert said["mail"] == "text, filled in 50%" and said["id"] == "whole number, filled in 100%" and "who.name" in said and "ana" not in str(said).casefold().replace("name", "")


def test_a_program_signs_in_once_and_goes_on_page_by_page():
    said = [(200, {}, {"access_token": "pass-1", "expires_in": 3600}), (200, {}, {"data": [{"n": 1}], "nextPageToken": "b"}), (200, {}, {"data": [{"n": 2}]})]
    with system(said) as (address, asked):
        there = connect.System(address, connect.SignIn(f"{address}/token", "me", "secret"))
        assert [r["n"] for r in there.pages("objects", "data", "nextPageToken", token="pageToken", pageSize=1)] == [1, 2]
        assert b"client_credentials" in asked[0][3] and [a[2].get("Authorization") for a in asked[1:]] == ["Bearer pass-1"] * 2 and "pageToken=b" in asked[2][1]


def test_a_refused_sign_in_repeats_no_secret():
    with system([(401, {}, {"error": "wrong secret: hunter2"})]) as (address, _):
        with pytest.raises(connect.Refused) as said:
            connect.System(address, connect.SignIn(f"{address}/token", "me", "hunter2")).call("GET", "x")
        assert "hunter2" not in str(said.value)


ENVELOPE = '<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>%s</s:Body></s:Envelope>'


def test_soap_reads_an_answer_and_a_fault_and_sends_a_change_once():
    good = ENVELOPE % '<GetCarResponse xmlns="urn:cars"><Car><Id>7</Id></Car><Car><Id>8</Id></Car><Note/></GetCarResponse>'
    fault = ENVELOPE % "<s:Fault><faultcode>s:Client</faultcode><faultstring>No such car</faultstring></s:Fault>"
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aa">]>' + ENVELOPE[21:] % "<a/>"
    with system([(200, {}, good.encode()), (500, {}, fault.encode()), (200, {}, bomb.encode()), (200, {}, b"<html>")]) as (address, asked):
        there = connect.System(address, {"Authorization": "x"})
        assert there.soap("cars.asmx", "urn:cars", "GetCar", Id="7 & <8>") == {"Car": [{"Id": "7"}, {"Id": "8"}], "Note": ""}
        assert b"7 &amp; &lt;8&gt;" in asked[0][3] and {k.casefold(): v for k, v in asked[0][2].items()}["soapaction"] == '"GetCar"'
        with pytest.raises(connect.Refused, match="No such car"):
            there.soap("cars.asmx", "urn:cars", "GetCar", Id=1)
        for _ in range(2):
            with pytest.raises(connect.Refused, match="SOAP answer"):
                there.soap("cars.asmx", "urn:cars", "GetCar", Id=1)
    assert len(asked) == 4


def test_a_system_that_is_down_gets_a_rest():
    with system(lambda n: (503, {}, {}) if n <= 5 else (200, {}, {"ok": True})) as (address, asked):
        there = connect.System(address, tries=1)
        for _ in range(8):
            with pytest.raises(connect.Refused):
                there.call("GET", "x")
        assert len(asked) == 5  # And not 8.
        there.rests = 0
        assert there.call("GET", "x") == {"ok": True} and there.failed == 0
