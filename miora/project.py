"""Fixed project links and fail-closed release capability status.

GitHub authentication, when needed, is delegated to the user's browser. The local
server never fetches a release, captures credentials or executes an updater.
"""
import re
from urllib.parse import urlencode

REPOSITORY = "https://github.com/Sh1kami/Miora"
OFFICIAL_SITE = "https://sh1kami.github.io/Miora/"
SOURCE_PREVIEW = "v0.1.0-dev-preview.1"
SOURCE_COMMIT = "7b382ae8650ccce7f27f2edf524e13bb73780929"

def release_policy(release):
    """Classify display-only metadata; never consider it installation authority.

    Until there is a separately vetted native verifier with a pinned publisher
    trust root, all packages remain blocked, even metadata claiming signatures.
    This deliberately does not download, verify or execute package bytes.
    """
    unknown = {"candidate":None,"classification":"unknown","canInstall":False,"reason":"trusted_native_updater_unavailable"}
    if not isinstance(release,dict):return unknown
    tag=release.get("tag_name")
    if not isinstance(tag,str) or len(tag)>80 or not re.fullmatch(r"v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:-[a-z0-9]+(?:[.-][a-z0-9]+)*)?",tag):
        return unknown
    if release.get("html_url")!=REPOSITORY+"/releases/tag/"+tag or release.get("draft") is not False:
        return unknown
    # Asset names, URLs and arbitrary claims are never passed to an executor.
    assets=release.get("assets")
    if not isinstance(assets,list) or len(assets)>100:return unknown
    return {"candidate":tag,"classification":"source_only" if not assets else "unverified_assets",
            "canInstall":False,"reason":"trusted_native_updater_unavailable"}

def project_status():
    # Exact released source baseline from owner-approved release. This
    # is a recorded fact, not a live availability or update result.
    recorded={"tag_name":SOURCE_PREVIEW,"html_url":REPOSITORY+"/releases/tag/"+SOURCE_PREVIEW,"draft":False,"assets":[]}
    return {
        "repository":REPOSITORY,
        "site_source":REPOSITORY+"/tree/gh-pages",
        "site":OFFICIAL_SITE,
        "site_live":True,
        "releases":REPOSITORY+"/releases",
        "known_release":recorded["html_url"],
        "known_release_tag":SOURCE_PREVIEW,
        "known_release_commit":SOURCE_COMMIT,
        "feedback":{
            "bug":REPOSITORY+"/issues/new?"+urlencode({"title":"[Баг] "}),
            "idea":REPOSITORY+"/issues/new?"+urlencode({"title":"[Идея] "})
        },
        "update":{
            "discovery":"user_browser_github",
            "live_checked":False,
            "automatic_check":False,
            "trusted_package_verifier":False,
            "recorded_release":release_policy(recorded)
        }
    }
