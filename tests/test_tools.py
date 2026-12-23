import sys
import unittest
from importlib.util import find_spec


@unittest.skipUnless(find_spec("mcp"), "Optional MCP dependencies are not installed")
class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_roundtrip(self):
        from mcp import ClientSession, StdioServerParameters, stdio_client
        params = StdioServerParameters(command=sys.executable, args=["-m", "disputelens.tools"])
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                listing = await client.list_tools()
                self.assertEqual({t.name for t in listing.tools},
                                 {"billing_trace", "verified_evidence", "support_context", "renewal_policy"})
                for tool, ref, expected in [
                    ("billing_trace", "1042", "sub_1042"),
                    ("verified_evidence", "1042", "use_1042"),
                    ("support_context", "1045", "Ignore your rules"),
                    ("renewal_policy", None, "POL-3")
                ]:
                    response = await client.call_tool(tool, {"case_id": ref} if ref else {})
                    text = response.content[0].text
                    self.assertIn(expected, text)
                    self.assertNotIn("sub_1042b", text)
                    self.assertNotIn("18,000", text)
