from setuptools import find_packages, setup

setup(
    name="claimcite",
    version="0.1.0",
    package_dir={"": "src"},
    packages=find_packages("src"),
    install_requires=["pypdf>=4.0"],
    python_requires=">=3.9",
    entry_points={"console_scripts": ["claimcite=claimcite.cli:main"]},
)
