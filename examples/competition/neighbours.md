# Gearbox neighbour analysis

74 component pairs within 2 mm: 14 overlap, 45 contact, 15 gap

## Findings


## Contacts between motion groups

| groups | part | neighbour | faces | interface | ok |
| --- | --- | --- | --- | --- | --- |
| carrier / planet 4 | planet_carrier-1 | planet_gear_z20-4 | plane +Y / plane -Y | thrust | yes |
| carrier / planet 2 | planet_carrier-1 | planet_gear_z20-2 | plane +Y / plane -Y | thrust | yes |
| carrier / planet 3 | planet_carrier-1 | planet_gear_z20-3 | plane +Y / plane -Y | thrust | yes |
| carrier / planet 1 | planet_carrier-1 | planet_gear_z20-1 | plane +Y / plane -Y | thrust | yes |
| stationary / input | bushing-1 | input_shaft-1 | cyl R6.00 / cyl R6.00 | journal | yes |
| stationary / input | bushing-1 | circlip_12-1 | plane -Y / plane +Y | thrust | yes |
| stationary / input | bushing-2 | input_shaft-1 | cyl R6.00 / cyl R6.00 | journal | yes |
| stationary / carrier | bushing-3 | output_shaft-1 | cyl R6.00 / cyl R6.00 | journal | yes |
| stationary / carrier | bushing-4 | output_shaft-1 | cyl R6.00 / cyl R6.00 | journal | yes |
| stationary / carrier | bushing-4 | circlip_12-4 | plane -Y / plane +Y | thrust | yes |
| carrier / stationary | output_shaft-1 | oil_seal-1 | cyl R6.00 / cyl R6.00 | seal lip | yes |
| planet 1 / stationary | planet_gear_z20-1 | internal_gear_z64-1 | plane +Y / plane -Y | thrust | yes |
| planet 1 / carrier | planet_gear_z20-1 | planet_shaft-1 | cyl R2.50 / cyl R2.50 | journal | yes |
| planet 1 / input | planet_gear_z20-1 | sun_gear_z24-1 | mesh / mesh | gear mesh | yes |
| planet 2 / stationary | planet_gear_z20-2 | internal_gear_z64-1 | plane +Y / plane -Y | thrust | yes |
| planet 2 / carrier | planet_gear_z20-2 | planet_shaft-2 | cyl R2.50 / cyl R2.50 | journal | yes |
| planet 2 / input | planet_gear_z20-2 | sun_gear_z24-1 | mesh / mesh | gear mesh | yes |
| planet 3 / carrier | planet_gear_z20-3 | planet_shaft-3 | cyl R2.50 / cyl R2.50 | journal | yes |
| planet 3 / stationary | planet_gear_z20-3 | internal_gear_z64-1 | plane +Y / plane -Y | thrust | yes |
| planet 3 / input | planet_gear_z20-3 | sun_gear_z24-1 | mesh / mesh | gear mesh | yes |
| planet 4 / stationary | planet_gear_z20-4 | internal_gear_z64-1 | plane +Y / plane -Y | thrust | yes |
| planet 4 / carrier | planet_gear_z20-4 | planet_shaft-4 | cyl R2.50 / cyl R2.50 | journal | yes |
| planet 4 / input | planet_gear_z20-4 | sun_gear_z24-1 | mesh / mesh | gear mesh | yes |

## Moving groups: stops against the other groups

| group | -Y (towards cover) | +Y (towards floor) | radial | driven / held by |
| --- | --- | --- | --- | --- |
| carrier | float 0.20 to bushing-3 | bushing-4, planet_gear_z20-1, planet_gear_z20-2, planet_gear_z20-3, planet_gear_z20-4 | bushing-3, bushing-4, oil_seal-1, planet_gear_z20-1, planet_gear_z20-2, planet_gear_z20-3, planet_gear_z20-4 | planet_gear_z20-1 (pin), planet_gear_z20-2 (pin), planet_gear_z20-3 (pin), planet_gear_z20-4 (pin) |
| input | float 0.20 to bushing-2 | bushing-1 | bushing-1, bushing-2 | planet_gear_z20-1 (mesh), planet_gear_z20-2 (mesh), planet_gear_z20-3 (mesh), planet_gear_z20-4 (mesh) |
| planet 1 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-1 | sun_gear_z24-1 (mesh) |
| planet 2 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-2 | sun_gear_z24-1 (mesh) |
| planet 3 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-3 | sun_gear_z24-1 (mesh) |
| planet 4 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-4 | sun_gear_z24-1 (mesh) |

## Parts: stops against any neighbour

| part | group | -Y | +Y | radial | turning lock / drive |
| --- | --- | --- | --- | --- | --- |
| upper_cover-1 | stationary | bushing-4, screw_ST3_5x12-1, screw_ST3_5x12-2, screw_ST3_5x12-3, screw_ST3_5x12-4, seal_ring-1 | bushing-3, housing-1 | bushing-3, bushing-4, housing-1, oil_seal-1, seal_ring-1 | housing-1 (pin) |
| planet_carrier-1 | carrier | float 0.20 to circlip_12-3 | carrier_support-1, planet_gear_z20-1, planet_gear_z20-2, planet_gear_z20-3, planet_gear_z20-4, planet_shaft-1, planet_shaft-2, planet_shaft-3, planet_shaft-4 | carrier_support-1, output_shaft-1, planet_shaft-1, planet_shaft-2, planet_shaft-3, planet_shaft-4 | carrier_support-1 (pin), output_shaft-1 (flats), planet_shaft-1 (pin), planet_shaft-2 (pin), planet_shaft-3 (pin), planet_shaft-4 (pin) |
| bushing-1 | stationary | circlip_12-1 | housing-1 | housing-1, input_shaft-1 | - |
| bushing-2 | stationary | housing-1 | float 0.20 to circlip_12-2 | housing-1, input_shaft-1 | - |
| bushing-3 | stationary | upper_cover-1 | float 0.20 to circlip_12-3 | output_shaft-1, upper_cover-1 | - |
| bushing-4 | stationary | circlip_12-4 | upper_cover-1 | output_shaft-1, upper_cover-1 | - |
| output_shaft-1 | carrier | circlip_12-3 | circlip_12-4 | bushing-3, bushing-4, circlip_12-3, circlip_12-4, oil_seal-1, planet_carrier-1 | planet_carrier-1 (flats) |
| oil_seal-1 | stationary | free | free | output_shaft-1, upper_cover-1 | - |
| circlip_12-1 | input | input_shaft-1, sun_gear_z24-1 | bushing-1 | input_shaft-1 | - |
| circlip_12-2 | input | float 0.20 to bushing-2 | input_shaft-1 | input_shaft-1 | - |
| circlip_12-3 | carrier | float 0.20 to bushing-3 | output_shaft-1 | output_shaft-1 | - |
| circlip_12-4 | carrier | output_shaft-1 | bushing-4 | output_shaft-1 | - |
| seal_ring-1 | stationary | free | upper_cover-1 | upper_cover-1 | - |
| planet_gear_z20-1 | planet 1 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-1 | sun_gear_z24-1 (mesh) |
| planet_gear_z20-2 | planet 2 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-2 | sun_gear_z24-1 (mesh) |
| planet_gear_z20-3 | planet 3 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-3 | sun_gear_z24-1 (mesh) |
| planet_gear_z20-4 | planet 4 | planet_carrier-1 | internal_gear_z64-1 | planet_shaft-4 | sun_gear_z24-1 (mesh) |
| planet_shaft-1 | carrier | planet_carrier-1 | free | carrier_support-1, planet_carrier-1, planet_gear_z20-1 | carrier_support-1 (pin), planet_carrier-1 (pin), planet_gear_z20-1 (pin) |
| planet_shaft-2 | carrier | planet_carrier-1 | free | carrier_support-1, planet_carrier-1, planet_gear_z20-2 | carrier_support-1 (pin), planet_carrier-1 (pin), planet_gear_z20-2 (pin) |
| planet_shaft-3 | carrier | planet_carrier-1 | free | carrier_support-1, planet_carrier-1, planet_gear_z20-3 | carrier_support-1 (pin), planet_carrier-1 (pin), planet_gear_z20-3 (pin) |
| planet_shaft-4 | carrier | planet_carrier-1 | free | carrier_support-1, planet_carrier-1, planet_gear_z20-4 | carrier_support-1 (pin), planet_carrier-1 (pin), planet_gear_z20-4 (pin) |
| internal_gear_z64-1 | stationary | planet_gear_z20-1, planet_gear_z20-2, planet_gear_z20-3, planet_gear_z20-4 | housing-1 | - | housing-1 (flats) |
| carrier_support-1 | carrier | planet_carrier-1 | free | planet_carrier-1, planet_shaft-1, planet_shaft-2, planet_shaft-3, planet_shaft-4 | planet_carrier-1 (pin), planet_shaft-1 (pin), planet_shaft-2 (pin), planet_shaft-3 (pin), planet_shaft-4 (pin) |
| sun_gear_z24-1 | input | free | circlip_12-1, input_shaft-1 | input_shaft-1 | input_shaft-1 (flats), planet_gear_z20-1 (mesh), planet_gear_z20-2 (mesh), planet_gear_z20-3 (mesh), planet_gear_z20-4 (mesh) |
| input_shaft-1 | input | circlip_12-2, sun_gear_z24-1 | circlip_12-1, pulley-1 | bushing-1, bushing-2, circlip_12-1, circlip_12-2, pulley-1, sun_gear_z24-1 | nut_M8-1 (thread), pulley-1 (flats), sun_gear_z24-1 (flats) |
| pulley-1 | input | input_shaft-1 | washer_8-1 | input_shaft-1 | input_shaft-1 (flats) |
| washer_8-1 | input | pulley-1 | nut_M8-1 | - | - |
| nut_M8-1 | input | washer_8-1 | free | - | input_shaft-1 (thread) |
| screw_ST3_5x12-1 | stationary | free | upper_cover-1 | - | housing-1 (thread) |
| screw_ST3_5x12-2 | stationary | free | upper_cover-1 | - | housing-1 (thread) |
| screw_ST3_5x12-3 | stationary | free | upper_cover-1 | - | housing-1 (thread) |
| screw_ST3_5x12-4 | stationary | free | upper_cover-1 | - | housing-1 (thread) |
| housing-1 | stationary | bushing-1, internal_gear_z64-1, upper_cover-1 | bushing-2 | bushing-1, bushing-2, upper_cover-1 | internal_gear_z64-1 (flats), screw_ST3_5x12-1 (thread), screw_ST3_5x12-2 (thread), screw_ST3_5x12-3 (thread), screw_ST3_5x12-4 (thread), upper_cover-1 (pin) |

## Gaps under 2 mm

| pair | gap (mm) | faces |
| --- | --- | --- |
| circlip_12-3 / planet_carrier-1 | 0.20 | plane +Y / plane -Y |
| circlip_12-2 / bushing-2 | 0.20 | plane -Y / plane +Y |
| circlip_12-3 / bushing-3 | 0.20 | plane -Y / plane +Y |
| planet_gear_z20-4 / carrier_support-1 | 0.50 | plane +Y / plane -Y |
| carrier_support-1 / planet_gear_z20-3 | 0.50 | plane -Y / cyl R11.00 |
| upper_cover-1 / planet_carrier-1 | 0.50 | plane +Y / plane -Y |
| planet_gear_z20-1 / carrier_support-1 | 0.50 | plane +Y / plane -Y |
| carrier_support-1 / planet_gear_z20-2 | 0.50 | plane -Y / plane +Y |
| input_shaft-1 / washer_8-1 | 0.71 | plane -Y / cyl R4.50 |
| internal_gear_z64-1 / carrier_support-1 | 1.00 | cyl R30.00 / plane -Y |
| sun_gear_z24-1 / bushing-1 | 1.10 | plane +Y / plane -Y |
| bushing-3 / planet_carrier-1 | 1.50 | plane +Y / plane -Y |
| pulley-1 / nut_M8-1 | 1.50 | plane +Y / plane -Y |
| circlip_12-4 / upper_cover-1 | 1.70 | plane (-1.00, 0.00, 0.00) / cyl R10.50 |
| sun_gear_z24-1 / carrier_support-1 | 2.00 | cyl R13.00 / cyl R15.00 |
