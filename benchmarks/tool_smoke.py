"""Test model-directed tool selection using synthetic data."""

import json
import time

from qr.config import load_settings
from qr.llm import LocalLLM


INVENTORY = {
    "TEST-001": {
        "product": "Business laptop",
        "quantity": 37,
        "unit": "EA",
    }
}

DELIVERY = {
    "TEST-001": {
        "delivery_date": "2027-01-15",
        "destination": "Test warehouse",
    }
}


def lookup_inventory(product_id: str) -> dict:
    return INVENTORY.get(
        product_id,
        {"error": "Product not found"},
    )


def lookup_delivery(product_id: str) -> dict:
    return DELIVERY.get(
        product_id,
        {"error": "Delivery record not found"},
    )


TOOL_REGISTRY = {
    "lookup_inventory": lookup_inventory,
    "lookup_delivery": lookup_delivery,
}


def build_tool(name: str, description: str) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {
                        "type": "string",
                        "description": "Product identifier",
                    }
                },
                "required": ["product_id"],
                "additionalProperties": False,
            },
        },
    }


TOOLS = [
    build_tool(
        "lookup_inventory",
        "Find product names, quantities and units.",
    ),
    build_tool(
        "lookup_delivery",
        "Find delivery dates and destinations.",
    ),
]


def run_case(
    llm: LocalLLM,
    question: str,
    expected_tool: str,
    expected_value: str,
) -> bool:

    messages = [
        {
            "role": "system",
            "content": (
                "You are an evidence-grounded assistant. "
                "Use the available tools to retrieve facts. "
                "Do not guess missing information. "
                "Answer concisely using tool results."
            ),
        },
        {
            "role": "user",
            "content": question,
        },
    ]

    selected_tools = []
    start = time.perf_counter()

    # Bounded execution for this smoke test.
    for step in range(4):

        response = llm.chat(messages, TOOLS)

        choice = response.choices[0]
        message = choice.message

        if choice.finish_reason == "length":
            print("FAIL: Model output was truncated.")
            return False

        if not message.tool_calls:

            answer = message.content or ""

            elapsed = time.perf_counter() - start

            passed = (
                selected_tools == [expected_tool]
                and expected_value in answer
            )

            print(f"\nQuestion: {question}")
            print(f"Selected tools: {selected_tools}")
            print(f"Final answer: {answer}")
            print(f"Elapsed seconds: {elapsed:.2f}")
            print(f"Result: {'PASS' if passed else 'FAIL'}")

            return passed

        messages.append(
            message.model_dump(exclude_none=True)
        )

        for call in message.tool_calls:

            name = call.function.name

            selected_tools.append(name)

            print(f"Step {step + 1}: {name}")

            try:
                arguments = json.loads(
                    call.function.arguments
                )

                if name not in TOOL_REGISTRY:
                    raise ValueError("Unknown tool")

                if not isinstance(arguments, dict):
                    raise ValueError("Invalid arguments")

                if set(arguments) != {"product_id"}:
                    raise ValueError("Unexpected arguments")

                if not isinstance(
                    arguments["product_id"], str
                ):
                    raise ValueError("Invalid product ID")

                result = TOOL_REGISTRY[name](**arguments)

            except (ValueError, TypeError) as exc:

                result = {
                    "error": str(exc)
                }

            print(f"Tool result: {result}")

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result),
                }
            )

    print("FAIL: Maximum agent steps reached.")
    return False


def main():

    settings = load_settings()
    llm = LocalLLM(settings)

    cases = [
        (
            "What quantity is requested for TEST-001?",
            "lookup_inventory",
            "37",
        ),
        (
            "What is the delivery date for TEST-001? "
            "Use YYYY-MM-DD format.",
            "lookup_delivery",
            "2027-01-15",
        ),
    ]

    passed = 0

    for question, tool, value in cases:

        passed += run_case(
            llm,
            question,
            tool,
            value,
        )

    print(f"\nSmoke test: {passed}/{len(cases)} passed")

    raise SystemExit(
        0 if passed == len(cases) else 1
    )


if __name__ == "__main__":
    main()