from serde import serde, SerdeError
from serde.json import from_json


@serde(require_optional_fields=True)
class Foo:
    a: int | None


def main() -> None:
    s = '{"a": null}'
    print(f"From Json: {from_json(Foo, s)}")

    try:
        from_json(Foo, "{}")
    except SerdeError as e:
        print(e)


if __name__ == "__main__":
    main()
