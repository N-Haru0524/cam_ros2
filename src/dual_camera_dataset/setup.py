from setuptools import find_packages, setup


package_name = "dual_camera_dataset"


setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", ["launch/dual_camera_recorder.launch.py"]),
    ],
    install_requires=["setuptools", "PyYAML"],
    zip_safe=True,
    maintainer="Haruto Nagai",
    maintainer_email="u598104j@ecs.osaka-u.ac.jp",
    description="Dual USB camera dataset recorder for ROS 2.",
    license="MIT",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "dual_camera_recorder = dual_camera_dataset.node:main",
        ],
    },
)
