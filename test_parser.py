from simple_parser import parse_command


def test_hello():
    """Test hello command."""
    result = parse_command("hello")
    assert "Hello" in result
    print("Hello test passed")


def test_add_808():
    """Test add 808 command."""
    result = parse_command("add 808")
    assert "Adding" in result
    print("Add 808 test passed")


def test_unknown():
    """Test unknown command."""
    result = parse_command("asdfasdf")
    assert "don't understand" in result
    print("Unknown command test passed")


if __name__ == "__main__":
    test_hello()
    test_add_808()
    test_unknown()
    print("\nAll tests passed!")
