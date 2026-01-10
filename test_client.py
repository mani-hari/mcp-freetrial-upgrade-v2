#!/usr/bin/env python3
"""
Simple test client for the Cloud SQL Upgrade MCP Server.
This script prompts for parameters and invokes the MCP tool.
"""
import asyncio
import json
import sys
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run_upgrade_tool():
    """Run the Cloud SQL upgrade tool with user input."""
    print("=" * 60)
    print("Cloud SQL Free Trial Upgrade & Customization Tool")
    print("=" * 60)
    print()

    # Get required parameters
    project_id = input("Enter GCP Project ID: ").strip()
    instance_id = input("Enter Cloud SQL Instance ID: ").strip()

    if not project_id or not instance_id:
        print("Error: Project ID and Instance ID are required!")
        sys.exit(1)

    print("\n--- Optional Configuration ---")
    print("Press Enter to skip any optional parameter\n")

    # Machine tier options
    print("Common Machine Tiers:")
    print("  - db-f1-micro      (Shared-core, 0.6GB RAM)")
    print("  - db-g1-small      (Shared-core, 1.7GB RAM)")
    print("  - db-n1-standard-1 (1 vCPU, 3.75GB RAM)")
    print("  - db-n1-standard-2 (2 vCPU, 7.5GB RAM)")
    print("  - db-n1-standard-4 (4 vCPU, 15GB RAM)")
    print("  - db-custom-2-8192 (2 vCPU, 8GB RAM - Custom)")
    print("  - db-custom-4-16384 (4 vCPU, 16GB RAM - Custom)")
    tier = input("\nMachine tier: ").strip()

    # Availability type options
    print("\nAvailability Types:")
    print("  - ZONAL    (Single zone, lower cost)")
    print("  - REGIONAL (Multi-zone HA, higher availability)")
    availability = input("\nAvailability type: ").strip().upper()

    # Build configuration
    target_config = {}

    if tier:
        target_config["tier"] = tier

    if availability in ["ZONAL", "REGIONAL"]:
        target_config["availability_type"] = availability

    # Build arguments
    arguments = {
        "project_id": project_id,
        "instance_id": instance_id
    }

    if target_config:
        arguments["target_configuration"] = target_config

    print("\n" + "=" * 60)
    print("Configuration Summary:")
    print("=" * 60)
    print(json.dumps(arguments, indent=2))
    print("=" * 60)

    confirm = input("\nProceed with upgrade? (y/n): ").strip().lower()
    if confirm != 'y':
        print("Aborted.")
        sys.exit(0)

    print("\nStarting upgrade process...\n")

    # Connect to the MCP server and call the tool
    server_params = StdioServerParameters(
        command="python3",
        args=["server.py"],
        env=None
    )

    async with AsyncExitStack() as stack:
        stdio_transport = await stack.enter_async_context(stdio_client(server_params))
        stdio, write = stdio_transport
        session = await stack.enter_async_context(ClientSession(stdio, write))

        await session.initialize()

        # List available tools
        tools = await session.list_tools()
        print(f"Available tools: {[tool.name for tool in tools.tools]}\n")

        # Call the upgrade tool
        result = await session.call_tool("cloudsql_upgrade_and_customize", arguments)

        print("\n" + "=" * 60)
        print("Result:")
        print("=" * 60)
        for content in result.content:
            print(content.text)
        print("=" * 60)


def main():
    """Main entry point."""
    try:
        asyncio.run(run_upgrade_tool())
    except KeyboardInterrupt:
        print("\n\nOperation cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n\nError: {str(e)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
