# 11: Authoring support — capability lookup and targeted gap exploration

**What to build:** a flow-authoring agent can ask "is there a verified Capability for this?" and get a direct
answer. If there isn't, it triggers a targeted exploration limited to that gap (a Goal scoped to the missing
Capability, starting from the nearest known State), and the result is written back into the App Model so the next
request finds it. Exposed through the MCP server alongside the existing GUI map tools.

Stories: 32, 33, 34.

**Blocked by:** 09, 10

**Status:** ready-for-agent

- [ ] Lookup returns matching verified Capabilities (with params) or an explicit "none" plus the nearest known area/State
- [ ] Gap exploration on a fake app explores only the gap's branch (other Frontier items untouched) and ends with a verified Capability written back
- [ ] Repeating the same lookup afterwards finds it with no exploration
- [ ] New MCP tool(s) added; `INSTRUCTIONS`, tool descriptions and README tool table updated in the same change; existing GUI map tools unchanged
