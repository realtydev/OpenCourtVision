"""Include the source registry as package data in built distributions."""

from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

REGISTRY_SOURCE = "models/registry.yaml"


class BuildPyWithRegistry(build_py):
    @property
    def registry_output(self):
        return str(Path(self.build_lib) / "opencourtvision" / "models" / "registry.yaml")

    def run(self):
        super().run()
        if not self.editable_mode:
            self.copy_file(REGISTRY_SOURCE, self.registry_output)

    def get_source_files(self):
        return [*super().get_source_files(), REGISTRY_SOURCE]

    def get_outputs(self, include_bytecode=True):
        return [*super().get_outputs(include_bytecode), self.registry_output]

    def get_output_mapping(self):
        return {**super().get_output_mapping(), self.registry_output: REGISTRY_SOURCE}


setup(cmdclass={"build_py": BuildPyWithRegistry})
