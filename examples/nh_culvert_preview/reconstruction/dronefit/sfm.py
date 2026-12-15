from pathlib import Path
import pycolmap as p
db='sfm.db'
e=p.FeatureExtractionOptions(num_threads=6);e.sift.max_num_features=4500
r=p.ImageReaderOptions(camera_model='SIMPLE_RADIAL',camera_params='1070,800,450,0')
p.extract_features(db,'images',reader_options=r,camera_mode=p.CameraMode.SINGLE,extraction_options=e,device=p.Device.cpu)
m=p.FeatureMatchingOptions(num_threads=8)
p.match_exhaustive(db,matching_options=m,device=p.Device.cpu)
o=p.IncrementalPipelineOptions(num_threads=6,min_model_size=3,random_seed=110)
o.mapper.init_min_tri_angle=4
o.mapper.init_min_num_inliers=30
Path('sfm').mkdir(exist_ok=True)
models=p.incremental_mapping(db,'images','sfm',options=o)
for key,v in models.items():
 print(v.summary());print([i.name for i in v.images.values()])
