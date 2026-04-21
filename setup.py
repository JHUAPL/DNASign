import pathlib
from setuptools import setup, find_packages

# (1) read README for long description
HERE = pathlib.Path(__file__).parent
long_description = (
    (HERE / "README.md").read_text(encoding="utf-8")
    if (HERE / "README.md").exists()
    else ""
)


# (2) read requirements.txt
def parse_requirements(path="requirements.txt"):
    lines = pathlib.Path(path).read_text().splitlines()
    reqs = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    return reqs


setup(
    name="DNASign",
    version="0.0.1",
    description="System for protecting the integrity of digital genomic data",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Dillon Prendergast, Charles Frick, Kristina Zudock, Joseph Hirsh",
    python_requires=">=3.12.3",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    install_requires=parse_requirements("requirements.txt"),
    include_package_data=True,
    classifiers=[
        "Programming Language :: Python :: 3Operating System :: OS Independent"
    ],
)
