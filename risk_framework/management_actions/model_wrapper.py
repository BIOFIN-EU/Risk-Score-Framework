import numpy as np
from risk_framework.web_api.utils import get_country_wkt, load_poligon_gdf
from rasterio.warp import reproject, Resampling, calculate_default_transform
from rasterio.transform import from_origin
from rasterio.mask import mask
from shapely.geometry import mapping, shape, Polygon, MultiPolygon
from rasterio import features
import numpy as np
from risk_framework.species_models.glc_retrieve import GLCModel

from risk_framework.biodiversity_risk.model_wrapper import BiofinBiodiversityRiskModelWrapper
from risk_framework.climate_resilience.base_cr_model import BaseCRModel
from risk_framework.management_actions.priority_models import MAPriorityModel
from risk_framework.web_api.utils import apply_geometry_mask_to_raster, generate_geo_uuid



class BiofinMAPriorityModelWrapper(object):
    def __init__(
        self,
        geo_id,
        country_code,
        wkt_polygon,
        risk_retrieval_method, #retrieve_or_calculate_risk_future_or_current
        sri_retrieval_method, #retrieve_or_calculate_sri_future_or_current
        sri_logic_type,
        sri_correction_method,
        sri_species_list,
        crop_to_polygon,
        risk_model,
        risk_type,
        db,
    ):
        self.country_code = country_code
        self.geo_id = geo_id
        self.country_only_geo_id = generate_geo_uuid(self.country_code)
        self.wkt_polygon = wkt_polygon
        if wkt_polygon is None or wkt_polygon == "":
            self.wkt_polygon = get_country_wkt(country_code)
        self.risk_retrieval_method = risk_retrieval_method
        self.sri_retrieval_method = sri_retrieval_method
        self.sri_logic_type = sri_logic_type
        self.sri_correction_method = sri_correction_method
        self.sri_species_list = sri_species_list
        self.crop_to_polygon = crop_to_polygon
        self.risk_model = risk_model
        self.risk_type = risk_type
        self.raster_nodata = -9999.0
        # Mapping from string labels to integers
        self.risk_resilience_class_mapping = {'low': 0, 'medium': 1, 'high': 2}
        self.db = db
        self.setup_models()

    def setup_models(self):
        self.cr_model = BaseCRModel()
        self.ma_model = MAPriorityModel(
            risk_thresholds=None, # will be override by model info, once the model is executed
            resilience_thresholds=self.cr_model.get_ling_thresholds()
        )

    def get_raster_and_meta_from_sri_response_object(self, climate_scenario, climate_model, period, future):
        reg_index_response = self.sri_retrieval_method(
            self.sri_species_list, self.country_code, self.wkt_polygon, self.country_only_geo_id,
            climate_scenario, climate_model, period,
            self.sri_logic_type, self.sri_correction_method,
            self.db,
            future=future
        )
        meta = reg_index_response.raster_data.meta

        raster_array = np.array(reg_index_response.raster_data.raster, dtype=np.float64)
        return reg_index_response, raster_array, meta

    def get_raster_and_meta_from_risk_response_object(self):
        climate_scenario = 'current'
        period = climate_scenario
        climate_model = None
        # sri_override_species_list = self.sri_species_list
        # if sri_override_species_list:
        #     sri_override_species_list = sri_override_species_list.split(',')
        crop_to_polygon = True
        reg_index_response = self.risk_retrieval_method(
            self.country_code,
            self.wkt_polygon,
            self.geo_id,
            climate_scenario,
            climate_model,
            period,
            self.sri_logic_type,
            self.sri_correction_method,
            self.sri_species_list,
            crop_to_polygon,
            self.risk_model,
            self.risk_type,
            self.db,
            future=False
        )
        meta = reg_index_response.raster_data.meta

        raster_array = np.array(reg_index_response.raster_data.raster, dtype=np.float64)
        return reg_index_response, raster_array, meta

    def align_rasters(self, rasters_list, metas_list):
        """
        Align all rasters to the reference raster shape and bounds
        """
        reference_meta = metas_list[0]
        reference_raster = rasters_list[0]
        h = reference_meta['height']
        w = reference_meta['width']
        aligned_rasters = []

        # Create reference transform
        ref_transform = from_origin(
            reference_meta['transform'][2],
            reference_meta['transform'][5],
            reference_meta['transform'][0],
            abs(reference_meta['transform'][4])
        )
        aligned_rasters.append(reference_raster)
        for raster, meta in zip(rasters_list[1:], metas_list[1:]):
            # Create destination array with reference shape
            dest = np.full((h, w), reference_meta['nodata'], dtype=reference_raster.dtype)

            # Create source transform
            src_transform = from_origin(
                meta['transform'][2],
                meta['transform'][5],
                meta['transform'][0],
                abs(meta['transform'][4])
            )

            # Simple reprojection
            reproject(
                source=raster,
                destination=dest,
                src_transform=src_transform,
                src_crs=meta['crs'],
                src_nodata=meta['nodata'],
                dst_transform=ref_transform,
                dst_crs=reference_meta['crs'],
                dst_nodata=reference_meta['nodata'],
                resampling=Resampling.bilinear
            )
            aligned_rasters.append(dest)

        return aligned_rasters


    def retrieve_all_sri_raster_and_meta(self, climate_model):
        sri_regs = {}
        sri_rasters = {}
        sri_metas = {}
        print('retrieve SRI current, |-2040 and |-2060 periods..')
        print('retrieve SRI current..')

        climate_scenario = 'current'
        period = climate_scenario
        future = False
        curr_sri_reg, curr_sri_raster, curr_sri_meta = self.get_raster_and_meta_from_sri_response_object(
            climate_scenario, climate_model, period, future)
        sri_regs['current'] = curr_sri_reg
        sri_rasters['current'] = curr_sri_raster
        sri_metas['current'] = curr_sri_meta

        future = True
        for climate_scenario in ["ssp245", "ssp585"]:
            for period in ["2021-2040", "2041-2060"]:
                print(f'retrieve SRI using scenario {climate_scenario}, and perido {period}')

                fut_sri_reg, fut_sri_raster, fut_sri_meta = self.get_raster_and_meta_from_sri_response_object(
                climate_scenario, climate_model, period, future)

                sri_key = f'{climate_scenario}_{period}'
                sri_regs[sri_key] = fut_sri_reg
                sri_rasters[sri_key] = fut_sri_raster
                sri_metas[sri_key] = fut_sri_meta
        aligned_rasters = self.align_rasters(list(sri_rasters.values()), list(sri_metas.values()))
        sri_key_list = list(sri_rasters.keys())
        for a_rasters_i, sri_key in enumerate(sri_key_list):
            sri_rasters[sri_key] = aligned_rasters[a_rasters_i]
        return sri_regs, sri_rasters, sri_metas


    def calculate_resilience_raster_and_meta(self, climate_model):
        sri_regs, sri_rasters, sri_metas = self.retrieve_all_sri_raster_and_meta(climate_model)
        current = sri_rasters['current']
        base_meta = sri_metas['current']
        ssp245_2040 = sri_rasters['ssp245_2021-2040']
        ssp245_2060 = sri_rasters['ssp245_2041-2060']
        ssp585_2040 = sri_rasters['ssp585_2021-2040']
        ssp585_2060 = sri_rasters['ssp585_2041-2060']
        cr_raster = self.cr_model.run(
            current,
            ssp245_2040,
            ssp245_2060,
            ssp585_2040,
            ssp585_2060
        )
        self.sri_ids = [sri.id for sri in sri_regs.values()]
        return cr_raster, base_meta

    def update_input_rasters_to_categories(self, cr_raster, risk_raster):
        cr_raster_cls =  self._classify_input_raster(cr_raster, self.ma_model.resilience_thresholds)
        risk_raster_cls = self._classify_input_raster(risk_raster, self.ma_model.risk_thresholds)

        return cr_raster_cls, risk_raster_cls


    def _classify_input_raster(self, array, thresholds):
        # Output filled with nodata (cast to int8)
        out = np.full(array.shape, self.raster_nodata, dtype=np.int8)

        # Simple valid mask
        mask = array != self.raster_nodata
        valid_vals = array[mask]

        if valid_vals.size == 0:
            return out


        # Reuse _classify_value and immediately map to int
        classify_and_map = lambda v: self.risk_resilience_class_mapping[self.ma_model._classify_value(v, thresholds)]
        vec_func = np.vectorize(classify_and_map, otypes=[np.int8])

        out[mask] = vec_func(valid_vals)
        return out


    def calculate_priority_raster_etc_and_meta(self, climate_model):
        cr_raster, cr_meta = self.calculate_resilience_raster_and_meta(climate_model)

        risk_reg, risk_raster, risk_meta = self.get_raster_and_meta_from_risk_response_object()
        self.risk_xai = risk_reg.xai_summary.get('xai_humam_text', {})


        print('Cropping to polygon..')
        if self.crop_to_polygon:
            self.polygon_gdf = load_poligon_gdf(self.wkt_polygon)
            cr_raster, cr_meta = apply_geometry_mask_to_raster(self.polygon_gdf, cr_raster, cr_meta, crop=True, nodata=self.raster_nodata)
            risk_raster, risk_meta = apply_geometry_mask_to_raster(self.polygon_gdf, risk_raster, risk_meta, crop=True, nodata=self.raster_nodata)

        rasters_list = [cr_raster, risk_raster]
        metas_list = [cr_meta, risk_meta]
        default_meta = metas_list[0]
        cr_raster, risk_raster = self.align_rasters(rasters_list, metas_list)

        # update some settings to proper formatting and threshodls
        self.sri_species_list = risk_reg.sri_species_list
        self.ma_model.risk_thresholds = risk_reg.risk_ling_thresholds
        self.risk_reg_id = risk_reg.id
        print('Running MA priority model..')
        priority_raster = self.ma_model.run(risk_raster, cr_raster)
        print('Done...')
        return priority_raster, cr_raster, risk_raster, default_meta

    def calculate_categories_percentages(self, priority_raster):
        valid = priority_raster[priority_raster != self.raster_nodata]

        # Count occurrences of each category
        categories, counts = np.unique(valid, return_counts=True)

        percentages = {
            int(cat): {
                "count": int(count),
                "percentage": float(count / counts.sum() * 100)
            }
            for cat, count in zip(categories, counts)
        }
        return percentages

    def generate_polygons(self, priority_raster, priority_meta, categories_dict):
        """
        Generate polygons for each priority category from the priority raster.
        Returns:
            Dictionary mapping priority category to WKT polygon(s)
        """
        priority_categories = categories_dict
        result_polygons = {}

        clip_geom = self.polygon_gdf.geometry.iloc[0]
        # Get unique priority values (excluding nodata)
        unique_values = np.unique(priority_raster)
        unique_values = unique_values[unique_values != self.raster_nodata]

        for value in unique_values:
            if value in priority_categories:
                # Create binary mask for this priority value
                mask = (priority_raster == value).astype(np.uint8)

                # Extract polygons using rasterio features
                shapes = list(features.shapes(mask, mask=mask, transform=priority_meta['transform']))

                # Collect polygons for this category
                polygons = []
                for polygon_shape, polygon_value in shapes:
                    if polygon_value == 1:
                        geom = shape(polygon_shape)
                        if geom.is_valid and not geom.is_empty:
                            polygons.append(geom)

                # Convert to MultiPolygon if multiple polygons exist
                # if len(polygons) == 1:
                #     result_polygons[value] = polygons[0].wkt
                # elif len(polygons) > 1:
                multipolygon = MultiPolygon(polygons)
                clipped = multipolygon.intersection(clip_geom)
                if clipped.is_empty:
                    continue
                result_polygons[int(value)] = clipped.wkt
                # else:
                    # result_polygons[value] = None

        return result_polygons

    def get_top_categories(self, percentages, top_n=2):

        reverse_index = top_n * -1
        top_n_items = [
            self.ma_model.get_category_info()[k]['label']
            for k,v in sorted(percentages.items(), key=lambda x: x[1]['count'], reverse=False)[reverse_index:]
        ]
        top_n_items.reverse()
        return top_n_items


    def get_climate_res_xai(self):

        climate_resilience_xai = {
              "template": "Furthermore, based on {{climate_projections}} and {{urban_expansion}} modelling, this area demonstrates a majority of {{climate_resilience}} in the face of a future worst-case scenario for climate-change.",
              "placeholders": {
                "climate_projections": {
                  "text": "future climate projections",
                  "data_type": "climate_projection_models"
                },
                "urban_expansion": {
                  "text": "projected urban expansion",
                  "data_type": "urban_expansion_forecast"
                },
                "climate_resilience": {
                  "text": f"{self.cr_dominant_class} climate-resilience",
                  "data_type": "climate_resilience_metrics"
                }
              }
        }
        return climate_resilience_xai

    def prepare_xai_humam_text_dict(self, perc_cat):
        ma_template_start = "Given these converging factors of overall ({{biodiversity_loss_factors}} and {{climate_resilience_factor}}), we suggest that the following {{management_actions}} should be prioritised: "
        top_priority = ', '.join(self.get_top_categories(perc_cat))
        ma_template_end = ". Capital allocation toward nature-positive activities within these intervention types should improve biodiversity outcomes while strengthening long-term resilience against future climate and urbanisation pressures."
        ma_template = ma_template_start + top_priority + ma_template_end
        ma_priority_xai = {
            "template": ma_template,
            "placeholders": {
            "biodiversity_loss_factors": {
                "text": f"{self.risk_dominant_class} biodiversity vulnerability",
                "data_type": "biodiversity_loss_assessment"
            },
            "climate_resilience_factor": {
                "text": f"{self.cr_dominant_class} climate-resilience",
                "data_type": "climate_resilience_metrics"
            },
            "management_actions": {
                "text": "Management Actions Categories",
                "data_type": "climate_resilience_metrics"
            }
            }
        }
        xai_humam_text = {
            'detailed_explanation': [
                self.risk_xai,
                self.get_climate_res_xai(),
                ma_priority_xai,
            ]
        }
        return xai_humam_text

    def run(self, climate_model='EC-Earth3-Veg'):
        priority_raster, cr_raster, risk_raster, priority_meta = self.calculate_priority_raster_etc_and_meta(climate_model)
        cr_raster_cls, risk_raster_cls = self.update_input_rasters_to_categories(cr_raster, risk_raster)
        # mean_raster_value = float(np.mean(priority_raster[valid_mask]))
        # std_raster_value =  float(np.std(priority_raster[valid_mask]))
        cr_category_info = self.cr_model.get_category_info()
        valid_mask = priority_raster != self.raster_nodata
        cr_classes, cr_counts = np.unique(cr_raster_cls[valid_mask], return_counts=True)
        self.cr_dominant_class = cr_category_info[cr_classes[np.argmax(cr_counts)]]['label']

        risk_category_info = BiofinBiodiversityRiskModelWrapper.get_category_info(self.risk_model)
        risk_classes, risk_counts = np.unique(risk_raster_cls[valid_mask], return_counts=True)
        self.risk_dominant_class = risk_category_info[risk_classes[np.argmax(risk_counts)]]['label']

        perc_cat = self.calculate_categories_percentages(priority_raster)
        # cats_polygons here

        priority_polygons = self.generate_polygons(priority_raster, priority_meta, self.ma_model.get_category_info())

        cr_polygons = self.generate_polygons(cr_raster_cls, priority_meta, cr_category_info)

        risk_polygons = self.generate_polygons(risk_raster_cls, priority_meta, risk_category_info)

        return {
            "country_code": self.country_code,
            "wkt_polygon": self.wkt_polygon,
            "climate_models": [climate_model],
            "sri_species_list": self.sri_species_list,
            'sri_logic_type': self.sri_logic_type,
            'sri_correction_method': self.sri_correction_method,
            'crop_to_polygon': self.crop_to_polygon,
            'risk_model': self.risk_model,
            'risk_type': self.risk_type,
            'periods': ['current', '2021-2060'],
            'climate_scenarios': ['ssp245, ssp585'],
            'resilience_dominant_class': self.cr_dominant_class,
            # 'resilience_raster': self.cr_raster,
            # "raster_data": {
            #     "raster": priority_raster.tolist(),
            #     "meta": priority_meta,
            #     'summary_stats': {
            #         'mean_raster_value': mean_raster_value,
            #         'std_raster_value': std_raster_value
            #     },
            # },
            'resilience_polygons': cr_polygons,
            'risk_polygons': risk_polygons,
            'recommendations_polygons': priority_polygons,
            'recommendations_totals': perc_cat,
            'polygons_meta': {
                'recommendations_meta': self.ma_model.get_category_info(),
                'resilience_meta': cr_category_info,
                'risk_meta': risk_category_info,
            },
            'risk_id': self.risk_reg_id,
            'sri_ids': self.sri_ids,
            'xai_humam_text_json': self.prepare_xai_humam_text_dict(perc_cat),
        }



if __name__ == '__main__':

    import json
    import rasterio

    from risk_framework.web_api.utils import get_db
    from risk_framework.web_api.models.db_operations import (
        retrieve_or_calculate_sri_future_or_current,
        retrieve_or_calculate_risk_future_or_current
    )
    country_code = 'NL'
    db = list(get_db())[0]


    geo_id = generate_geo_uuid(country_code)
    wkt_polygon=None
    sri_retrieval_method = retrieve_or_calculate_sri_future_or_current
    risk_retrieval_method = retrieve_or_calculate_risk_future_or_current
    sri_logic_type = 'fuzzy'
    sri_correction_method = 'HFI'
    sri_species_list = None
    crop_to_polygon = True
    risk_model = 'EddamiriEtAl2026'
    risk_type = 'Full'
    climate_model = 'EC-Earth3-Veg'
    import ipdb; ipdb.set_trace()
    priority_model = BiofinMAPriorityModelWrapper(
        geo_id,
        country_code,
        wkt_polygon,
        risk_retrieval_method,
        sri_retrieval_method,
        sri_logic_type, sri_correction_method, sri_species_list,
        crop_to_polygon=crop_to_polygon, risk_model=risk_model, risk_type=risk_type, db=db
    )
    result = priority_model.run(climate_model=climate_model)
    import ipdb; ipdb.set_trace()

    # meta = result['raster_data']['meta']
    # dtype = meta['dtype']
    # # dtype = 'float64'
    # # predictor = meta['predictor']
    # # compress = meta['compress']
    # raster_value = result['raster_data']['raster']
    # # raster_value = out_image[0]  # Remove the band dimension
    # raster = np.array(raster_value, dtype=np.dtype(dtype))

    # rasterio_kwargs = meta
    # # # Save as GeoTIFF - rasterio handles the transform directly
    # with rasterio.open(
    #     f'raster_NL_ma.tif',
    #     'w',
    #     driver='GTiff',
    #     height=raster.shape[0],
    #     width=raster.shape[1],
    #     count=1,
    #     dtype=dtype,
    #     crs=meta['crs'],
    #     transform=meta['transform'],  # rasterio accepts the affine directly
    #     nodata=meta['nodata']
    # ) as dst:
    #     dst.write(raster, 1)

    # print(meta['nodata'])

    # exit()
    from shapely import wkt
    # Add this helper method to your class:
    def simplify_polygon(wkt_polygon, tolerance=0.01):
        """Simplify a WKT polygon with given tolerance"""
        geom = wkt.loads(wkt_polygon)
        simplified = geom.simplify(tolerance, preserve_topology=True)
        return simplified.wkt


    # json_fix = {int(k) : v for k, v in result['recommendations_polygons'].items()}
    result['wkt_polygon'] = simplify_polygon(result['wkt_polygon'])
    # json_fix['totals'] = result['recommendations_totals']
    # json_fix['meta'] = result['meta']['recommendations_meta']
    import ipdb; ipdb.set_trace()
    with open('example_ma.json', 'w') as f:
        json.dump(result, f, indent=4)

