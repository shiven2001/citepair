from setuptools import find_packages, setup

setup(
    name="citepair",
    version="0.1.0",
    package_dir={"": "skills/citepair/scripts"},
    packages=find_packages("skills/citepair/scripts"),
    install_requires=["pypdf>=4.0"],
    python_requires=">=3.9",
    entry_points={"console_scripts": ["citepair=citepair.cli:main"]},
)
