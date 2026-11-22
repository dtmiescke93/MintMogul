from .dataset import X402MarketDatasetBuilder
from .model3d import Model3DCollectionBuilder
from .nft import NftCollectionBuilder
from .python_package import PythonPackageBuilder
from .report import ResearchReportBuilder


def default_registry():
    from .. import Registry
    r = Registry()
    for b in (PythonPackageBuilder(), X402MarketDatasetBuilder(), ResearchReportBuilder(), NftCollectionBuilder(),
              Model3DCollectionBuilder()):
        r.register(b)
    r.load_catalog()
    return r
