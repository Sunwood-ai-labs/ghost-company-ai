"""Pinned upstream checkout and universal wheels. Verify every input before unpacking."""

REVISION = "85f00a9693fcbea727bb796b3371e8ecfb4cdabd"
ARCHIVE = "https://codeload.github.com/EvolvingLMMs-Lab/the-harness/tar.gz/" + REVISION
ARCHIVE_HASH = "918aaf87661e4434f9e1dfbb87cfbd5e8752bd1c87a7621cbedd29a2aa259078"
TREE_HASH = "90da7b1683a1b1ca4f0f06cb7e02427db27c707c207ed3b7bd398fc6cbb0d92a"
WHEELS = (
    (
        "https://files.pythonhosted.org/packages/ff/bc/b7522963b54202890eb22d327e70c83f42f2010bbc9365bcfb7fc48fab84/agent_space_protocol-0.1.0-py3-none-any.whl",
        "d613d767e43eb3639caed22a2dd5e4c5224e3d4ef49d3f0f85bf390f319606fb",
    ),
    (
        "https://files.pythonhosted.org/packages/84/03/0d3ce49e2505ae70cf43bc5bb3033955d2fc9f932163e84dc0779cc47f48/prompt_toolkit-3.0.52-py3-none-any.whl",
        "9aac639a3bbd33284347de5ad8d68ecc044b91a762dc39b7c21095fcd6a19955",
    ),
    (
        "https://files.pythonhosted.org/packages/82/3b/64d4899d73f91ba49a8c18a8ff3f0ea8f1c1d75481760df8c68ef5235bf5/rich-15.0.0-py3-none-any.whl",
        "33bd4ef74232fb73fe9279a257718407f169c09b78a87ad3d296f548e27de0bb",
    ),
    (
        "https://files.pythonhosted.org/packages/af/b5/123f13c975e9f27ab9c0770f514345bd406d0e8d3b7a0723af9d43f710af/wcwidth-0.2.14-py2.py3-none-any.whl",
        "a7bb560c8aee30f9957e5f9895805edd20602f2d7f720186dfd906e82b4982e1",
    ),
    (
        "https://files.pythonhosted.org/packages/b3/81/4da04ced5a082363ecfa159c010d200ecbd959ae410c10c0264a38cac0f5/markdown_it_py-4.2.0-py3-none-any.whl",
        "9f7ebbcd14fe59494226453aed97c1070d83f8d24b6fc3a3bcf9a38092641c4a",
    ),
    (
        "https://files.pythonhosted.org/packages/b3/38/89ba8ad64ae25be8de66a6d463314cf1eb366222074cfda9ee839c56a4b4/mdurl-0.1.2-py3-none-any.whl",
        "84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8",
    ),
    (
        "https://files.pythonhosted.org/packages/71/46/17f022dd3e953bf20a04a028a21ec746d942f8d2af30fa0f124fa0e6a684/pygments-2.21.0-py3-none-any.whl",
        "2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9",
    ),
)
