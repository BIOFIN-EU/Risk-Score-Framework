from risk_framework.web_api.utils import get_db
from risk_framework.web_api.models.db_operations import (
    retrieve_or_calculate_sri_future_or_current,
    retrieve_or_calculate_risk_future_or_current,
    retrieve_or_calculate_ch,
    retrieve_or_calculate_pa,
)
from risk_framework.web_api.models import (
    PriorityManagementActionsPolygonsDB,
    BiodiversityRiskIndexDB,
)
from risk_framework.management_actions.model_wrapper import BiofinMAPriorityModelWrapper
from risk_framework.biodiversity_risk.model_wrapper import BiofinBiodiversityRiskModelWrapper
from risk_framework.conf import LIMIT_COUNTRY_CODE

done_pma_ids = []
done_risk_ids = []

db = list(get_db())[0]

for country_code in LIMIT_COUNTRY_CODE:
    if country_code == 'IE':
        continue
    # --- Priority management actions ---
    priorities = db.query(PriorityManagementActionsPolygonsDB).filter(
        PriorityManagementActionsPolygonsDB.country_code == country_code
    ).all()
    for i, pma in enumerate(priorities):
        if pma.id in done_pma_ids:
            print(f'...ignoring [PMA {i + 1}/{len(priorities)}] {pma.id}')
            continue
        print(f'[PMA {i + 1}/{len(priorities)}] {pma.id}')
        wrapper = BiofinMAPriorityModelWrapper(
            pma.geo_id,
            pma.country_code,
            pma.geometry,
            retrieve_or_calculate_risk_future_or_current,
            retrieve_or_calculate_sri_future_or_current,
            pma.sri_logic_type,
            pma.sri_correction_method,
            pma.sri_species_list.split(','),
            crop_to_polygon=pma.bio_risk.crop_to_polygon,
            risk_model=pma.risk_model,
            risk_type=pma.risk_type,
            db=db,
        )
        result = wrapper.run(climate_model=pma.climate_model)
        pma.xai_humam_text_json = result['xai_humam_text_json']
        db.commit()
        done_pma_ids.append(pma.id)
        print(done_pma_ids)
    # --- Biodiversity risk ---
    risks = db.query(BiodiversityRiskIndexDB).filter(
        BiodiversityRiskIndexDB.country_code == country_code
    ).all()
    for i, risk in enumerate(risks):
        if risk.id in done_risk_ids:
            print(f'...ignoring [RISK {i + 1}/{len(risks)}] {risk.id}')
            continue
        print(f'[RISK {i + 1}/{len(risks)}] {risk.id}')
        wrapper = BiofinBiodiversityRiskModelWrapper(
            risk.geo_id,
            risk.country_code,
            risk.geometry,
            retrieve_or_calculate_ch,
            retrieve_or_calculate_pa,
            retrieve_or_calculate_sri_future_or_current,
            risk.sri_logic_type,
            risk.sri_correction_method,
            risk.sri_species_list.split(','),
            crop_to_polygon=risk.crop_to_polygon,
            risk_model=risk.risk_model,
            db=db,
        )
        result = wrapper.run(risk.climate_scenario, risk.climate_model, risk.period, risk.risk_type)
        risk.xai_summary_json = result['xai_data']['xai_summary_json']
        db.commit()
        done_risk_ids.append(risk.id)
        print(done_risk_ids)
