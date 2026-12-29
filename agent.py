"""
SolarSaathi AI - Smart Solar Quotation Agent (terminal chat)

How it works
------------
* The agent "solarsaathi-agent" lives in Microsoft Foundry. Its portal tools are:
  Knowledge base (Foundry IQ), MCP solar_data (sun hours + weather), Browser Automation,
  OpenAPI (FastAPI + PostgreSQL) and the A2A Messenger agent.
* This file adds the code tools for this chat session:
    - 6 function tools  (functions.py)
    - 1 MCP tool        (solar_data: Open-Meteo sun hours + weather, api/mcp_tools.py)
  Email (Outlook) is a portal MCP tool in Foundry.
* On start it creates a session version of the agent = portal tools + code tools.
  On exit it deletes that session version, so the Foundry agent stays clean.

Run:  python agent.py            (type)
      python agent.py --voice    (speak + listen, Azure AI Speech)
"""

import json
import os
import sys

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import FunctionTool, MCPTool
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from openai.types.responses.response_input_param import FunctionCallOutput, McpApprovalResponse

from functions import (
    calculate_financing,
    calculate_solar_system,
    compare_system_types,
    estimate_load,
    generate_quotation_pdf,
    read_electricity_bill,
)

load_dotenv()

PROJECT_ENDPOINT = os.getenv("PROJECT_ENDPOINT")
AGENT_NAME = os.getenv("AGENT_NAME", "solarsaathi-agent")
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")

# MCP server solar_data (api/mcp_tools.py: Open-Meteo sun hours + weather), served through ngrok
SOLAR_MCP_URL = os.getenv("SOLAR_MCP_URL", f"{PUBLIC_URL}/solar-mcp/mcp").strip()

# Python functions the agent can ask us to run
FUNCTIONS = {
    "read_electricity_bill": read_electricity_bill,
    "estimate_load": estimate_load,
    "calculate_solar_system": calculate_solar_system,
    "compare_system_types": compare_system_types,
    "calculate_financing": calculate_financing,
    "generate_quotation_pdf": generate_quotation_pdf,
}


# =====================================================================
# 1. FUNCTION TOOLS (definitions; the code is in functions.py)
# =====================================================================

def build_function_tools():
    bill_tool = FunctionTool(
        name="read_electricity_bill",
        description="Read a customer's electricity bill (image or PDF path) with Azure Content Understanding. "
                    "Returns the 12-month units history, average monthly units and the bill text "
                    "(name, address, 1-phase or 3-phase).",
        parameters={
            "type": "object",
            "properties": {
                "file_path": {"type": "string",
                              "description": "Path of the bill file, e.g. uploads/bill.png"},
            },
            "required": ["file_path"],
            "additionalProperties": False,
        },
        strict=True,
    )

    load_tool = FunctionTool(
        name="estimate_load",
        description="Estimate monthly electricity units from the customer's appliances when no bill is available.",
        parameters={
            "type": "object",
            "properties": {
                "appliances": {
                    "type": "array",
                    "description": "List of appliances",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string",
                                     "description": "e.g. fan, led light, 1.5 ton ac, fridge, water pump"},
                            "quantity": {"type": "integer"},
                            "hours_per_day": {"type": "number"},
                        },
                        "required": ["name", "quantity", "hours_per_day"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["appliances"],
            "additionalProperties": False,
        },
        strict=True,
    )

    system_tool = FunctionTool(
        name="calculate_solar_system",
        description="Size a solar system and calculate total cost, monthly saving and payback for one system type.",
        parameters={
            "type": "object",
            "properties": {
                "monthly_units": {"type": "number", "description": "Average monthly units (kWh)"},
                "sun_hours": {"type": "number", "description": "Peak sun hours of the city from get_sun_hours (MCP)"},
                "system_type": {"type": "string", "enum": ["on-grid", "hybrid", "off-grid"]},
            },
            "required": ["monthly_units", "sun_hours", "system_type"],
            "additionalProperties": False,
        },
        strict=True,
    )

    compare_tool = FunctionTool(
        name="compare_system_types",
        description="Compare on-grid, hybrid and off-grid systems (cost, saving, payback, backup) for the same customer.",
        parameters={
            "type": "object",
            "properties": {
                "monthly_units": {"type": "number"},
                "sun_hours": {"type": "number"},
            },
            "required": ["monthly_units", "sun_hours"],
            "additionalProperties": False,
        },
        strict=True,
    )

    financing_tool = FunctionTool(
        name="calculate_financing",
        description="Installment plan: 30% down payment, the rest over 12, 24 or 36 months with 15% flat markup per year.",
        parameters={
            "type": "object",
            "properties": {
                "total_cost": {"type": "number", "description": "Total system cost in PKR"},
                "months": {"type": "integer", "enum": [12, 24, 36]},
            },
            "required": ["total_cost", "months"],
            "additionalProperties": False,
        },
        strict=True,
    )

    quotation_tool = FunctionTool(
        name="generate_quotation_pdf",
        description="Create the customer's PDF quotation. Returns quotation_no, file path, system_kw and total_cost.",
        parameters={
            "type": "object",
            "properties": {
                "customer_name": {"type": "string"},
                "city": {"type": "string"},
                "monthly_units": {"type": "number"},
                "sun_hours": {"type": "number"},
                "system_type": {"type": "string", "enum": ["on-grid", "hybrid", "off-grid"]},
                "installment_months": {"type": "integer", "description": "0 for full payment, or 12, 24, 36"},
            },
            "required": ["customer_name", "city", "monthly_units", "sun_hours", "system_type", "installment_months"],
            "additionalProperties": False,
        },
        strict=True,
    )

    return [bill_tool, load_tool, system_tool, compare_tool, financing_tool, quotation_tool]


# =====================================================================
# 2. MCP TOOL (same pattern as the teacher's file)
# =====================================================================

# Labels added by this file (portal copies with these labels are replaced by the code version)
MCP_LABELS = ("solar_data", "leads_excel", "quotation_email", "gmail", "excel", "composio", "solar_weather", "web_fetch")



def build_mcp_tools():
    # MCP tool: sun hours + weather from Open-Meteo (same pattern as the teacher's file)
    mcp_tool = MCPTool(
        server_label="solar_data",
        server_url=SOLAR_MCP_URL,
        require_approval="never",
    )
    return [mcp_tool]


MCP_RULES = """
## Code tools for this session
- MCP solar_data (Open-Meteo): get_sun_hours(city) ALWAYS before sizing;
  get_weather(city, survey_date) before booking a survey.

## Outlook email (portal tool Outlook)
- Use outlook_SendEmail or outlook_SendEmailV2. Fill only To, Subject, Body and IsHtml=true.
  NEVER fill "From": the email goes from the signed-in Outlook account.
- The send action returns NO result when it works. A "returned no result" message means the
  email WAS SENT. Tell the customer it was sent and ask them to check Inbox and Junk.
- Call the send tool only ONCE per email. Only a real error message means it failed.
"""


# Real Composio tool slugs start with the app name in capitals
VALID_SLUG_PREFIXES = ("GMAIL_", "EXCEL_", "COMPOSIO_")


# =====================================================================
# 3. SESSION AGENT = portal tools + code tools
# =====================================================================

# Sections that older session versions appended to the instructions
OLD_RULE_MARKERS = ("## Code tools for this session", "## Leads sheet (MCP tool leads_excel)",
                    "## Leads and email (MCP tools", "## How to use the Composio MCP tools",
                    "## Outlook email (portal tool", "Leads Excel workbook (MCP excel)")


def clean_instructions(text: str) -> str:
    """Cut off rules that an old session version appended, so they are never added twice."""
    cut = min([i for i in (text.find(m) for m in OLD_RULE_MARKERS) if i >= 0], default=len(text))
    return text[:cut].rstrip()


SESSION_DESCRIPTION = "VS Code session (function + MCP tools from code)"


def delete_old_sessions(project_client):
    """Delete session versions left behind when a chat was closed without 'quit'."""
    try:
        versions = list(project_client.agents.list_versions(agent_name=AGENT_NAME))
    except Exception as e:
        print(f"(Could not list old session versions: {e})")
        return
    def is_session(v):
        # A session version made by this file has our function tools in it.
        # (A version saved in the portal can copy the description, so the description alone is not enough.)
        if not (getattr(v, "description", "") or "").startswith("VS Code session"):
            return False
        tools = (getattr(v, "definition", None) or {}).get("tools", []) or []
        return any((t.get("type") if isinstance(t, dict) else getattr(t, "type", "")) == "function" for t in tools)

    old = [v for v in versions if is_session(v)]
    if len(old) >= len(versions):          # never delete every version of the agent
        old = old[1:]
    for v in old:
        try:
            project_client.agents.delete_version(agent_name=AGENT_NAME, agent_version=v.version)
        except Exception:
            pass
    if old:
        print(f"Cleaned {len(old)} old session version(s): {', '.join('v' + str(v.version) for v in old)}")


def create_session_version(project_client):
    delete_old_sessions(project_client)
    base = project_client.agents.get(agent_name=AGENT_NAME).versions.latest
    definition = base.definition.as_dict()

    # Keep the portal tools (knowledge, A2A, browser, OpenAPI). Drop old copies of our code tools.
    portal_tools = [
        t for t in definition.get("tools", [])
        if t.get("type") != "function"
        and not (t.get("type") == "mcp" and t.get("server_label") in MCP_LABELS)
    ]
    mcp_tools = build_mcp_tools() if SOLAR_MCP_URL.startswith("http") else []
    if not mcp_tools:
        print("SOLAR_MCP_URL is empty -> solar_data MCP tool is not added.")
    code_tools = [t.as_dict() for t in build_function_tools() + mcp_tools]
    definition["tools"] = portal_tools + code_tools

    if mcp_tools:
        definition["instructions"] = clean_instructions(definition.get("instructions") or "") + "\n" + MCP_RULES

    session = project_client.agents.create_version(
        agent_name=AGENT_NAME,
        body={"definition": definition, "description": SESSION_DESCRIPTION},
    )
    print(f"Base agent: {AGENT_NAME} v{base.version} -> session version v{session.version}")
    print(f"Portal tools: {', '.join(t.get('type') for t in portal_tools) or 'none'}")
    mcp_names = [t["server_label"] for t in code_tools if t.get("type") == "mcp"]
    print(f"Code tools:   {len(code_tools) - len(mcp_names)} function tools + MCP: {', '.join(mcp_names)}")
    return session


# =====================================================================
# 4. RUN TOOL CALLS
# =====================================================================

READ_ONLY_WORDS = ("SEARCH", "LIST", "GET", "FETCH", "CONNECTION", "SCHEMA")


SCHEMA_CHECKED = {"done": False}   # becomes True after COMPOSIO_SEARCH_TOOLS has run


def ask_approval(item) -> bool:
    """Human-in-the-loop: show what the agent wants to send and ask before it runs.
    Read-only calls (search / list / get) are approved automatically."""
    name = getattr(item, "name", "")
    if any(w in name.upper() for w in READ_ONLY_WORDS) and "EXECUTE" not in name.upper():
        if "SEARCH" in name.upper() or "SCHEMA" in name.upper():
            SCHEMA_CHECKED["done"] = True
        print(f"   🔎 auto-approved (read-only): {item.server_label}.{name}")
        return True
    try:
        args = json.dumps(json.loads(getattr(item, "arguments", "") or "{}"), indent=2, ensure_ascii=False)
    except ValueError:
        args = getattr(item, "arguments", "")
    print(f"\n   ⚠️  The agent wants to run {item.server_label}.{name} with:\n{args}")

    # Guard: reject invented tool slugs so the agent searches for the real one
    try:
        slugs = [t.get("tool_slug", "") for t in json.loads(item.arguments or "{}").get("tools", [])]
    except (ValueError, AttributeError):
        slugs = []
    bad = [x for x in slugs if not x.startswith(VALID_SLUG_PREFIXES)]
    if bad:
        print(f"   ❌ Rejected automatically: {bad} is not a real Composio tool (use e.g. GMAIL_SEND_EMAIL, EXCEL_ADD_TABLE_ROW).")
        return False
    if slugs and not SCHEMA_CHECKED["done"]:
        print("   ❌ Rejected automatically: call COMPOSIO_SEARCH_TOOLS first to get the exact argument names.")
        return False
    answer = input("   Approve? (y/n): ").strip().lower()
    approved = answer in ("y", "yes")
    print("   ✅ Approved" if approved else "   ❌ Rejected")
    return approved


def handle_tool_calls(response):
    """Run function calls locally and approve MCP calls. Returns the outputs to send back."""
    outputs = []
    for item in response.output:
        if item.type == "function_call":
            print(f"   ⚙️  {item.name}({item.arguments})")
            fn = FUNCTIONS.get(item.name)
            try:
                result = fn(**json.loads(item.arguments)) if fn else json.dumps({"error": "Unknown function"})
            except Exception as ex:
                result = json.dumps({"error": str(ex)})
            outputs.append(FunctionCallOutput(type="function_call_output", call_id=item.call_id, output=result))

        elif item.type == "mcp_approval_request" and item.id:
            approve = ask_approval(item)
            outputs.append(McpApprovalResponse(type="mcp_approval_response", approve=approve,
                                               approval_request_id=item.id))

        elif item.type == "mcp_call":
            print(f"   🔌 MCP {item.server_label}.{item.name}")

        elif item.type not in ("message", "reasoning", "mcp_list_tools"):
            print(f"   🔧 {item.type}")   # knowledge, A2A, browser, OpenAPI run inside Foundry
    return outputs


# =====================================================================
# 5. CHAT
# =====================================================================

def check_server() -> bool:
    """The OpenAPI and MCP tools call our FastAPI server through ngrok. Check it is up first."""
    import urllib.request

    try:
        req = urllib.request.Request(f"{PUBLIC_URL}/docs", headers={"ngrok-skip-browser-warning": "1"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"❌ {PUBLIC_URL} is not reachable ({e}).")
        print("   Start the API (cd api; uvicorn main:app --port 8000) and ngrok first, then run agent.py again.")
        return False


def main():
    # python agent.py --voice  -> speak to the agent and hear its replies (Azure AI Speech)
    voice_mode = "--voice" in sys.argv
    if voice_mode:
        from voice import listen, speak

    os.system("cls" if os.name == "nt" else "clear")
    print("☀️  SolarSaathi AI - Smart Solar Quotation Agent   (type 'quit' to exit)")
    if voice_mode:
        print("🎙️  Voice mode: press Enter and speak, or type your message.")
    print()
    if not check_server():
        return

    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=PROJECT_ENDPOINT, credential=credential) as project_client,
        project_client.get_openai_client() as openai_client,
    ):
        session = create_session_version(project_client)
        agent_ref = {"agent_reference": {"name": AGENT_NAME, "type": "agent_reference"}}
        conversation = openai_client.conversations.create()

        try:
            while True:
                user_input = input("\nYOU: ").strip()
                if voice_mode and not user_input:
                    user_input = listen().strip()
                    if user_input:
                        print(f"YOU (voice): {user_input}")
                if user_input.lower().strip(".!? ") in ("quit", "exit"):
                    break
                if not user_input:
                    continue

                try:
                    openai_client.conversations.items.create(
                        conversation_id=conversation.id,
                        items=[{"type": "message", "role": "user", "content": user_input}],
                    )
                    response = openai_client.responses.create(
                        conversation=conversation.id, extra_body=agent_ref, input=[]
                    )

                    # Keep running tools until the agent has its final answer (max 15 rounds)
                    for _ in range(15):
                        if response.status == "failed":
                            break
                        outputs = handle_tool_calls(response)
                        if not outputs:
                            break
                        response = openai_client.responses.create(
                            conversation=conversation.id, extra_body=agent_ref, input=outputs
                        )

                    if response.status == "failed":
                        print("\n❌ Response failed:", response.error)
                    else:
                        print("\nSOLARSAATHI:", response.output_text)
                        if voice_mode:
                            speak(response.output_text)

                except Exception as ex:
                    print(f"\n❌ Error: {ex}\n   Check Foundry > Agents > {AGENT_NAME} > Traces for details.")

        except KeyboardInterrupt:
            pass
        finally:
            try:
                project_client.agents.delete_version(agent_name=AGENT_NAME, agent_version=session.version)
                print(f"\nSession version v{session.version} deleted. Goodbye! ☀️")
            except Exception as e:
                print(f"\nCould not delete session version v{session.version}: {e}")


if __name__ == "__main__":
    main()

