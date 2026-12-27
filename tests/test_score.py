from copy import deepcopy
import pytest
from netdoctor.score import score, template


def test_missing_invalid_and_unsupported():
    raw = dict(
        digest="test",
        documents=[{"id": "guide-disk"}, {"id": "guide-dns"}],
        retrieval=[],
        cases=[
            dict(
                id=i,
                measurements={"disk": 92},
                expected="disk",
                seconds=1,
                reply=None
                if refs is None
                else {"issue": "disk", "citations": refs, "answer": "92% used."},
            )
            for i, refs in enumerate(
                [None, [], ["invented"], ["guide-dns"], ["guide-disk"], ["guide-disk"]]
            )
        ],
    )
    review = deepcopy(template(raw))
    for r in review["review"]:
        r.update(
            faithful=r["id"] == 5,
            note="test fixture",
            supported_ids=["guide-disk"] if r["id"] == 5 else [],
        )
    result = score(raw, review)
    assert result["replies"] == 5 and result["cases"] == 6
    assert result["citations"] == 4 and result["valid_ids"] == 3 and result["relevant_ids"] == 2
    assert result["supported_citations"] == result["cases_fully_cited"] == result["faithful"] == 1
    raw["cases"][1]["reply"]["answer"] = "changed"
    with pytest.raises(ValueError, match="evidence changed"):
        score(raw, review)
