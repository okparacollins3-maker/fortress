from src.logic import LogicBridge


def main() -> None:
    bridge = LogicBridge(retry_count=0, strict_verify=False)
    capabilities = bridge.capabilities().as_dict()

    print("Logic Capability Matrix")
    for key, value in capabilities.items():
        print(f"- {key}: {value}")


if __name__ == "__main__":
    main()
