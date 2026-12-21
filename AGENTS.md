# Project instructions

This repository distributes the APINebula image skill as a plugin for both Codex (ChatGPT desktop app, Codex CLI) and Claude Code, on macOS and Windows. Keep installation and execution portable across both platforms and both hosts; use pathlib and Python subprocess argument lists, not shell-specific commands.

The shared skill lives in plugin/skills/apinebula-imagegen/ (SKILL.md, scripts/, references/). Keep developer tests in the top-level tests/ and update install.py SKILL_FILES when runtime files change. Plugin manifests: plugin/.claude-plugin/plugin.json and plugin/.codex-plugin/plugin.json; marketplaces: .claude-plugin/marketplace.json and .agents/plugins/marketplace.json. Bump `version` in both plugin manifests together for every release. SKILL.md must not depend on host-only substitutions without a fallback: Codex does not expand ${CLAUDE_SKILL_DIR}.

The portable ZIP is a standalone skill installation for either or both hosts. Keep build tools in packaging/ and native build instructions in docs/build.md. Use install.py SKILL_FILES for the portable payload. Keep the portable runtime outside skill directories and launch scripts/run.py --bundled through the isolated bundled interpreter. Keep packaging/locks/ in sync with requirements.lock. Never commit generated runtimes, installer archives or signing material.

Three groups share one CLI. Standard gpt-image uses the async image-tasks API, image2-4k uses the synchronous Images API and gemini-* uses the nanobanana group's synchronous generateContent API. Keys are per group. Scripts run through scripts/run.py, which keeps the virtual environment outside the plugin folder.

Keep API and storage credentials in the user configuration directory outside this repository. Logs and task files must not expose credentials, presigned URLs or provider response bodies. Preserve task IDs across interrupted downloads; never automatically retry a generation POST, including synchronous nanobanana requests.

Run offline tests with python3 tests/run_tests.py in a full checkout. The installed scripts/run.py --self-test only checks imports and CLI startup. Live generation and storage tests require appropriate user authorization and credentials. Distinguish offline checks from actual Windows, host or provider validation.

When changing dependencies, update requirements.txt and requirements.lock together. Keep the installer, README and platform setup examples consistent. Use main as the default branch; use codex/ branches and pull requests for subsequent changes.
