# Gearbox design check

## Findings

- housing-1 / 11_internal_gear_z64-1: overlap 0.678 mm3 that is no fit
- 08_seal_ring-1: not held in group frame: axial-
- 10_planet_shaft-1: not held in group carrier: axial+
- 10_planet_shaft-2: not held in group carrier: axial+
- 10_planet_shaft-3: not held in group carrier: axial+
- 10_planet_shaft-4: not held in group carrier: axial+
- 11_internal_gear_z64-1: not held in group frame: axial-
- 12_carrier_support-1: not held in group carrier: axial+
- 13_sun_gear_z24-1: not held in group input: axial-

## Contacts between groups

| groups | parts | kind | ok |
| --- | --- | --- | --- |
| frame / planet 2 | 11_internal_gear_z64-1 / 09_planet_gear_z20-2 | thrust | yes |
| frame / planet 2 | 11_internal_gear_z64-1 / 09_planet_gear_z20-2 | line | yes |
| carrier / planet 4 | 03_planet_carrier-1 / 09_planet_gear_z20-4 | thrust | yes |
| frame / carrier | 06_oil_seal-1 / 05_output_shaft-1 | journal | yes |
| planet 3 / carrier | 09_planet_gear_z20-3 / 10_planet_shaft-3 | journal | yes |
| frame / planet 1 | 11_internal_gear_z64-1 / 09_planet_gear_z20-1 | thrust | yes |
| frame / planet 1 | 11_internal_gear_z64-1 / 09_planet_gear_z20-1 | line | yes |
| carrier / planet 1 | 10_planet_shaft-1 / 09_planet_gear_z20-1 | journal | yes |
| carrier / planet 2 | 03_planet_carrier-1 / 09_planet_gear_z20-2 | thrust | yes |
| frame / input | 04_bushing-1 / 14_input_shaft-1 | journal | yes |
| frame / planet 3 | 11_internal_gear_z64-1 / 09_planet_gear_z20-3 | thrust | yes |
| frame / planet 3 | 11_internal_gear_z64-1 / 09_planet_gear_z20-3 | line | yes |
| carrier / planet 3 | 03_planet_carrier-1 / 09_planet_gear_z20-3 | thrust | yes |
| carrier / planet 1 | 03_planet_carrier-1 / 09_planet_gear_z20-1 | thrust | yes |
| frame / planet 4 | 11_internal_gear_z64-1 / 09_planet_gear_z20-4 | thrust | yes |
| frame / planet 4 | 11_internal_gear_z64-1 / 09_planet_gear_z20-4 | line | yes |
| carrier / planet 2 | 10_planet_shaft-2 / 09_planet_gear_z20-2 | journal | yes |
| carrier / planet 4 | 10_planet_shaft-4 / 09_planet_gear_z20-4 | journal | yes |
| frame / carrier | 04_bushing-3 / 05_output_shaft-1 | journal | yes |
| frame / input | 04_bushing-2 / 14_input_shaft-1 | journal | yes |
| frame / input | 04_bushing-1 / 07_circlip_12-1 | thrust | yes |
| frame / carrier | 04_bushing-4 / 07_circlip_12-4 | thrust | yes |
| frame / carrier | 04_bushing-4 / 05_output_shaft-1 | journal | yes |
| planet 3 / input | 09_planet_gear_z20-3 / 13_sun_gear_z24-1 | line | yes |
| input / planet 4 | 13_sun_gear_z24-1 / 09_planet_gear_z20-4 | line | yes |
| planet 1 / input | 09_planet_gear_z20-1 / 13_sun_gear_z24-1 | line | yes |
| planet 2 / input | 09_planet_gear_z20-2 / 13_sun_gear_z24-1 | line | yes |

## Moving groups against the others

| group | axial - | axial + | radial | turning held by |
| --- | --- | --- | --- | --- |
| input | float 0.20 to 04_bushing-2 | 04_bushing-1 | 04_bushing-1, 04_bushing-2 | 09_planet_gear_z20-1 (line), 09_planet_gear_z20-2 (line), 09_planet_gear_z20-3 (line), 09_planet_gear_z20-4 (line) |
| carrier | float 0.20 to 04_bushing-3 | 04_bushing-4, 09_planet_gear_z20-1, 09_planet_gear_z20-2, 09_planet_gear_z20-3, 09_planet_gear_z20-4 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, 09_planet_gear_z20-1, 09_planet_gear_z20-2, 09_planet_gear_z20-3, 09_planet_gear_z20-4 | 09_planet_gear_z20-1 (journal), 09_planet_gear_z20-2 (journal), 09_planet_gear_z20-3 (journal), 09_planet_gear_z20-4 (journal) |
| planet 1 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-1 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |
| planet 3 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-3 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |
| planet 2 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-2 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |
| planet 4 | 03_planet_carrier-1 | 11_internal_gear_z64-1 | 10_planet_shaft-4 | 11_internal_gear_z64-1 (line), 13_sun_gear_z24-1 (line) |

## Parts in their group

| part | axial - | axial + | radial | turning held by |
| --- | --- | --- | --- | --- |
| 02_upper_cover-1 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, 08_seal_ring-1, 18_screw_ST3_5x12-1, 18_screw_ST3_5x12-2, 18_screw_ST3_5x12-3, 18_screw_ST3_5x12-4 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, housing-1 | 04_bushing-3, 04_bushing-4, 06_oil_seal-1, 08_seal_ring-1, housing-1 | 04_bushing-3 (fit), 04_bushing-4 (fit), 06_oil_seal-1 (fit), housing-1 (pin) |
| 04_bushing-1 | housing-1 | housing-1 | housing-1 | housing-1 (fit) |
| 04_bushing-2 | housing-1 | housing-1 | housing-1 | housing-1 (fit) |
| 04_bushing-3 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 (fit) |
| 04_bushing-4 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 (fit) |
| 05_output_shaft-1 | 07_circlip_12-3 | 07_circlip_12-4 | 03_planet_carrier-1, 07_circlip_12-3, 07_circlip_12-4 | 03_planet_carrier-1 (flat) |
| 06_oil_seal-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 | 02_upper_cover-1 (fit) |
| 07_circlip_12-1 | 13_sun_gear_z24-1, 14_input_shaft-1 | float 0.10 to 14_input_shaft-1 | 14_input_shaft-1 | - |
| 07_circlip_12-2 | float 0.10 to 14_input_shaft-1 | 14_input_shaft-1 | 14_input_shaft-1 | - |
| 07_circlip_12-3 | float 0.10 to 05_output_shaft-1 | 05_output_shaft-1 | 05_output_shaft-1 | - |
| 07_circlip_12-4 | 05_output_shaft-1 | float 0.10 to 05_output_shaft-1 | 05_output_shaft-1 | - |
| 08_seal_ring-1 | free | 02_upper_cover-1 | 02_upper_cover-1 | - |
| 10_planet_shaft-1 | 03_planet_carrier-1 | free | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 10_planet_shaft-2 | 03_planet_carrier-1 | free | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 10_planet_shaft-3 | 03_planet_carrier-1 | free | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 10_planet_shaft-4 | 03_planet_carrier-1 | free | 03_planet_carrier-1, 12_carrier_support-1 | 03_planet_carrier-1 (pin), 12_carrier_support-1 (pin) |
| 11_internal_gear_z64-1 | free | housing-1 | housing-1 | housing-1 (flat/line) |
| 12_carrier_support-1 | 03_planet_carrier-1 | free | 03_planet_carrier-1, 10_planet_shaft-1, 10_planet_shaft-2, 10_planet_shaft-3, 10_planet_shaft-4 | 03_planet_carrier-1 (pin), 10_planet_shaft-1 (pin), 10_planet_shaft-2 (pin), 10_planet_shaft-3 (pin), 10_planet_shaft-4 (pin) |
| 13_sun_gear_z24-1 | free | 07_circlip_12-1, 14_input_shaft-1 | 14_input_shaft-1 | 14_input_shaft-1 (flat) |
| 15_pulley-1 | 14_input_shaft-1 | 16_washer_8-1 | 14_input_shaft-1 | 14_input_shaft-1 (flat) |
| 16_washer_8-1 | 15_pulley-1 | 17_nut_M8-1 | clamped | clamped |
| 17_nut_M8-1 | 14_input_shaft-1, 16_washer_8-1 | 14_input_shaft-1 | 14_input_shaft-1 | 14_input_shaft-1 (fit) |
| 18_screw_ST3_5x12-1 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |
| 18_screw_ST3_5x12-2 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |
| 18_screw_ST3_5x12-3 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |
| 18_screw_ST3_5x12-4 | housing-1 | 02_upper_cover-1, housing-1 | housing-1 | housing-1 (fit) |

## Driving the carrier

Carrier turned 2.000 degrees; mate errors: none; back in place to 0.000000 mm.

| group | turn per carrier turn | rigid (mm) | off axis (mm) |
| --- | --- | --- | --- |
| frame | fixed, moved 0.000000 | | |
| input | 3.6667 | 0.000000 | 0.000000 |
| carrier | 1.0000 | 0.000000 | 0.000000 |
| planet 1 | -3.2000 | 0.000000 | 0.000000 |
| planet 3 | -3.2000 | 0.000000 | 0.000000 |
| planet 2 | -3.2000 | 0.000000 | 0.000000 |
| planet 4 | -3.2000 | 0.000000 | 0.000000 |

