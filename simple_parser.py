def parse_command(command):
    """Parse a simple command."""
    command = command.lower().strip()

    if "hello" in command:
        return "Hello! I'm FORTRESS."
    elif "add 808" in command:
        return "Adding 808... (pretend this works)"
    elif "help" in command:
        return "Try: 'hello', 'add 808', or 'quit'"
    elif "quit" in command:
        return None
    else:
        return "I don't understand that command."


def main():
    """Main program loop."""
    print("FORTRESS Simple Parser")
    print("Type 'help' for commands")
    print()

    while True:
        command = input("You: ")
        response = parse_command(command)

        if response is None:
            print("Goodbye!")
            break

        print(f"FORTRESS: {response}")
        print()


if __name__ == "__main__":
    main()
