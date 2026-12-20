from treekle import from_plain, to_plain

from benchmarks.sagent.pruning.configs import sagent
from benchmarks.trackinizer.long_horizon_memory.configs import trackinizer
from benchmarks.wesearch.configs import wesearch


def test_repo_topic_category_panel_hierarchy_is_composable() -> None:
    owners = {
        "wesearch": (wesearch(), 3, 27),
        "sagent": (sagent(), 1, 5),
        "trackinizer": (trackinizer(), 1, 13),
    }
    for name, (config, topic_count, panel_count) in owners.items():
        repo = config.make()
        assert repo.name == name
        assert len(repo.topics) == topic_count
        assert sum(len(category.panels) for topic in repo.topics for category in topic.categories) == panel_count
        assert all(
            panel.manifest is None or panel.manifest.is_file()
            for topic in repo.topics
            for category in topic.categories
            for panel in category.panels
        )


def test_repo_config_round_trips_through_treekle_as_trusted_snapshot() -> None:
    config = wesearch()
    payload = to_plain(config, dialect="json", target=type(config))
    rebuilt = from_plain(payload, type(config), allow_imports=True)

    assert rebuilt.name == "wesearch"
    assert tuple(topic.name for topic in rebuilt.topics) == (
        "agentic_research",
        "structured_knowledge_operations",
        "web_knowledge_access",
    )
