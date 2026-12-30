from radar.tours import stage


class AI:
    def ask(self, text, schema=None):
        assert "p1 |" in text and "Otel" not in text
        t = {"date": "2027-03-07", "title": "Tur", "why": "x", "query": "Budapest  day trip"}
        return {"tours": [t, t, t, {**t, "date": "2030-01-01"}], "tickets": [{"id": "p0", "query": "Budapest A"}, {"id": "p1", "query": "Budapest B"}, {"id": "p9", "query": "z"}], "do": [{"id": "m0", "query": "Budapest cruise"}]}


def test_tours():
    it = lambda n, e: {"kind": "sight", "name": n, "a": "10:00", "b": "11:00", "eur": e}
    s = {"label": "Budapeşte", "days": [{"date": "2027-03-07", "items": [it("A", 5), it("B", 0)]}], "musts": {"do": [{"name": "Tekne", "why": ""}]}}
    store = {"plans": {"x": {"stays": [s]}}}
    assert stage(store, None) == 0 and stage(store, AI()) == 1 and stage(store, AI()) == 0
    d = s["days"][0]
    assert [x["gyg"] for x in d["tours"]] == ["Budapest day trip"] * 2
    assert d["items"][0]["gyg"] == "Budapest A" and "gyg" not in d["items"][1] and s["musts"]["do"][0]["gyg"] == "Budapest cruise"
