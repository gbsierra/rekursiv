from pathlib import Path

from campaigns.instances.aircopbench.campaign import aircopbench
from evals.systemone_aircopbench.experiments import baseline, systemone

ROOT = Path(__file__).parents[2]


def test_aircopbench_campaign_and_systemone_eval_have_separate_boundaries() -> None:
    campaign = ROOT / "campaigns" / "instances" / "aircopbench"
    evaluation = ROOT / "evals" / "systemone_aircopbench"
    assert (campaign / "campaign.py").is_file()
    assert (campaign / "prompts" / "campaign.md").is_file()
    assert (evaluation / "experiments.py").is_file()
    assert baseline().make().treatment.name == "baseline"
    assert systemone().make().treatment.name == "systemone"


def test_aircopbench_campaign_uses_the_native_smolvlm2_starting_recipe() -> None:
    campaign = aircopbench().make()
    assert campaign.substrate_owner == "priml"
    assert campaign.substrate_factory == (
        "priml.baselines.aircopbench.experiments:exp_smolvlm2_dev"
    )
