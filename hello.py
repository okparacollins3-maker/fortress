def say_hello(name):
    """Say hello to someone."""
    print(f"Hello {name}! Welcome to FORTRESS.")


def main():
    """Main program."""
    print("What's your name?")
    name = input("> ")
    say_hello(name)


if __name__ == "__main__":
    main()
