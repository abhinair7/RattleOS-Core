import sys
from types import ModuleType, SimpleNamespace as Some

from service.foundry import RULES, Agent


def test_a_version_is_made_and_asked():
    made, asked = [], []
    for name in ("azure", "azure.ai", "azure.ai.projects", "azure.ai.projects.models"):
        sys.modules.setdefault(name, ModuleType(name))
    sys.modules["azure.ai.projects.models"].PromptAgentDefinition = lambda **given: given
    client = Some(responses=Some(create=lambda input: asked.append(input) or Some(output_text="Page 3")))
    project = Some(agents=Some(create_version=lambda **given: made.append(given) or Some(version=2)), get_openai_client=lambda agent_name: client)
    agent = Agent("papers", project)
    assert agent.make("a-model") == "2" and made == [{"agent_name": "papers", "definition": {"model": "a-model", "instructions": RULES}}]
    assert agent("", "Where?") == "Page 3" and agent("Be brief.", "Where?") == "Page 3" and asked == ["Where?", "Be brief.\n\nWhere?"]
