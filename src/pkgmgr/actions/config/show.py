import yaml

from pkgmgr.core.config.load import load_config
from pkgmgr.core.git.urls import redact_urls


def show_config(selected_repos, user_config_path, full_config=False):
    """
    Args:
        selected_repos: the repositories whose config entries are printed. A
            password inside an address is shown as `***`.
        user_config_path: the user config, which is merged over the defaults.
        full_config: print the entire merged config instead.
    """
    if full_config:
        merged = load_config(user_config_path)
        print(redact_urls(yaml.dump(merged, default_flow_style=False)))
    else:
        for repo in selected_repos:
            identifier = (
                f"{repo.get('provider')}/{repo.get('account')}/{repo.get('repository')}"
            )
            print(f"Repository: {identifier}")
            for key, value in repo.items():
                print(redact_urls(f"  {key}: {value}"))
            print("-" * 40)
