from __future__ import annotations

from typing import NamedTuple


class SignedCommit(NamedTuple):
    """
    Attributes:
        sha: the commit's name in the public history of this repository.
        headers: its lines before the signature.
        signature: the armored signature.
        message: its message.
    """

    sha: str
    headers: str
    signature: str
    message: str

    def raw(self) -> str:
        """
        Returns:
            The commit object, as `git cat-file commit` prints it.
        """
        signature = self.signature.replace("\n", "\n ")
        return f"{self.headers}gpgsig {signature}\n\n{self.message}"


SIGNED_COMMITS = {
    "44D8F11FD62F878E": SignedCommit(
        sha="3212f6cd31c487c809502d6e04e463621299b0bf",
        headers="""\
tree 55bd151fcb469222848de43d439607fcaffa7cc0
parent 3a093b0dab991e9ffd8cb6b6661580c27a55658b
author Kevin Veen-Birkenbach <kevin@veen.world> 1797943021 +0000
committer Kevin Veen-Birkenbach <kevin@veen.world> 1797943021 +0000
""",
        signature="""\
-----BEGIN PGP SIGNATURE-----

iQIzBAABCgAdFiEEYY3ue38Ck9Cf9bjJRNjxH9Yvh44FAmsqbu0ACgkQRNjxH9Yv
h47bYw/9HEV/Wp34gMU0DbLegHXJRFlE7WRji1ML3ImSRKpMZb95YymGK6uGCkLJ
sZSJ+SuKOo+XqPM3p6i/9zINuEMCA5cPXBCZZnLCYYt7fMNDmiuqqfN1NquhXYtf
wx/dXaKGxSNGrd3aG9VmH6jO1hln3XUiEn/Ws/Q4Imw7drns/gL+uViwyPkPRkpt
RsrNS+bfb6BXUeYERzoshgLYkEzSCIJK2RZ4JzCPo+W+4+hP7ffFqOEA4OisjhOu
AP1LowIecXM/4epcyRAtcaT1RaRNy2V50nyYkKWVCIUr2YPZZhuObpiBbr3Wzbec
fg5Lx24zUn6rCvOjANtSZXjJWrdYuAKq3i2eft575Qonfx7VYqOQeVD6i29lMWZ1
0oQAwumyzunP2CqFEBvfTJWTJarh0u5PkUFIfhJz0OSgeo2V4oGn+oFARe02AfZX
T4vunY0SDFfPPeyThxBSadamzbAsXeMJf5tEororo4eux+f2zcy5iso3FGt81JsK
MMtEszUGio2H14a/Oe99WnAwpoeT+0F0eMPZ+keK7vkB+z7/d/LCbQtFZaA/7SzW
wphBDQhV0zGf4yZBAcexBk9pD1622I/9LryrxGxBy+4ORyPO4J7LB9npV1byVGle
udZqVOExQzCCpVkNOllcE7TJEZq6TzyUDlKRIMv3W1Tl35DfzdU=
=HIym
-----END PGP SIGNATURE-----""",
        message="""\
Release version 2.18.0
""",
    ),
    "B5690EEEBB952194": SignedCommit(
        sha="3a093b0dab991e9ffd8cb6b6661580c27a55658b",
        headers="""\
tree dfa2593b84ef0d49808601a49109c096a3110f56
parent 15585df3df5b69a5a4aa2f4100162a83330cbb0e
parent dde9da8a09f9b0d968d28239c1b67e53f3fb1c9d
author Kevin Veen-Birkenbach <kevin@veen.world> 1797942408 +0100
committer GitHub <noreply@github.com> 1797942408 +0100
""",
        signature="""\
-----BEGIN PGP SIGNATURE-----

wsFcBAABCAAQBQJrKmyICRC1aQ7uu5UhlAAAqNcQAEhBB5fBdAOKcZhZfWgYS5we
ztPMNkPP94aYmTZ+aJd/nvthaRaZNtIQcQPIfdYwHNXiC1/1sYYLV3HDLLkdmbJ8
U0XQ0Wd08QmIl6je2Qrs251qyBFtnVtZf8lnjMrqHaPo7t3L4VstCim/FwjC70Zy
kE6l5SviYBRwVdRg73Nv/DXBV9FacMCUxBgmxaSmNEdeojL73mI/itePRs2qY6Lw
x7SqcA/uyxietXVCbU60MaRHj2Wh86uAWvKBKM8/Wq1NSZmOqWEO6iUm2T2mnRq3
QIDYwQlFC1jwCV72/ZXic2Cmv7R9eBrdOVDCm2K+ntILYrtXSdFZu4rRW5UiLr7s
LcsQpzPgtSls1l6GSGI1HVuJrh9+qUf8L4ZXV/o4Pz1iKwjnh4Da6IHZxUtCT5wN
h80+aUXenaxib7LoUBgix/c/ZoIa10m7blZPqyGtlQXNZF0nkNkmrXaG96z7HdMp
gMC4IQsKDtq2sxd/sqQyvvjlhbg5iucHRhjZHm/emfywDhqjL1N0QGdZumNiJKHy
ohAOKQ4ojAHInYUHQpyPiuFiFWV3GukHXu6INuzRF0TokcZOfNjq6d/uAsrCRmm+
NpA5IBXZTYLwJA/0dmM/9YOX+eyNOw90jmFyjJh+22RRQ50pEI0MSnHfa8MQ1ECS
RsxiziNenSnM1iwpaFUV
=1Yzo
-----END PGP SIGNATURE-----
""",
        message="""\
Merge pull request #92 from kevinveenbirkenbach/fix/repo-configure-followups

fix(repo): repo configure follow-ups to v2.17.0 (#86-#89)""",
    ),
}
