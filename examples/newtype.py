from typing import NewType

from serde import serde
from serde.json import from_json, to_json

UserId = NewType("UserId", int)
Tags = NewType("Tags", list[str])
Scores = NewType("Scores", dict[str, int])


@serde
class Foo:
    id: UserId
    tags: Tags
    scores: Scores


def main() -> None:
    f = Foo(id=UserId(10), tags=Tags(["a", "b"]), scores=Scores({"math": 90}))
    print(f"Into Json: {to_json(f)}")

    s = '{"id": 10, "tags": ["a", "b"], "scores": {"math": 90}}'
    print(f"From Json: {from_json(Foo, s)}")

    # A NewType can also be used at the top level.
    s = '["c", "d"]'
    print(f"From Json: {from_json(Tags, s)}")


if __name__ == "__main__":
    main()
