/** Pore volume divided by the inspected 3D region, both expressed in mm³. */
export function measuredCastingPorosity(inspectedVolumeMm3: number, poreVolumeMm3: number): number {
  if (!Number.isFinite(inspectedVolumeMm3) || inspectedVolumeMm3 <= 0 ||
      !Number.isFinite(poreVolumeMm3) || poreVolumeMm3 < 0 || poreVolumeMm3 > inspectedVolumeMm3) {
    throw new RangeError('Pore volume must fit a finite positive inspected volume')
  }
  return poreVolumeMm3 / inspectedVolumeMm3
}

export interface IndexedTriangleMesh {
  readonly positions: readonly number[]
  readonly indices: readonly number[]
}

export type MeshBooleanOperation = 'union' | 'intersection' | 'subtract'
export type BackendAvailability = 'cpu' | 'cuda' | 'unavailable'
export type JobState = 'queued' | 'running' | 'cancelling' | 'succeeded' | 'failed' | 'cancelled' | 'blocked'

export type SolverId = 'linear-elasticity' | 'casting-thermal' | 'rigid-body-dynamics' | 'nonlinear' |
  'contact' | 'structural-dynamics' | 'fatigue' | 'fracture' | 'multiphysics' | 'thermal-load' | 'fluid-structure' | 'field-probe' |
  'casting-optimization' | 'isaac-sim' | 'isaac-lab' | 'newton' | 'genesis-world' |
  'mujoco-playground' | 'cosmos' | 'fmi' | 'sumo' | 'vehicle-energy' | 'ev-charging' | 'rail' | 'rail-fleet' | 'station-crowd' | 'marine-voyage' | 'flight-dynamics' | 'satellite-orbit' | 'building-thermal' | 'power-grid' | 'heat-exchanger' | 'textile-drying' | 'cold-storage' | 'borehole-geology' | 'groundwater' | 'circuit-transient' | 'digital-input' | 'aquacrop' | 'fao56-weather' | 'irrigation-search' | 'operations' | 'water-oxygen' | 'animal-cohort' | 'tank-loop' | 'hydraulic-network' | 'water-world' | 'water-world-search' | 'battery' | 'battery-sizing' | 'powered-water' | 'calphad' | 'weather-grid' | 'solar-pv' | 'wind-power' | 'port-tide' | 'shore-power' | 'quay-crane' | 'rail-power-replay' | 'rail-fleet-power-replay' | ForestrySolverId | 'orchard-phenology' | 'orchard-root-zone' | 'board-thermal' | 'fluid-manifold' | 'hydraulic-heat' | 'thermal-buffer' | 'auxiliary-heat' | 'mujoco-cloth' | 'mujoco-garment' | 'garment-inspection' | 'garment-revision' | 'myohub-elbow' | 'myohub-elbow-inverse' | 'soft-indentation' | 'mushroom-room' | 'spacecraft-thermal' | 'coastal-wave' | 'geodesic-coastal-wave'

export interface CoastalWaveInput {
  readonly schemaVersion: 1
  readonly transectId: string
  readonly depthProfile: readonly { readonly distanceM: number; readonly depthM: number }[]
  readonly offshoreWave: { readonly periodSeconds: number; readonly heightM: number; readonly angleFromShoreNormalDeg: number }
  readonly breakingHeightRatio?: number
  readonly datum?: string
  readonly startAt?: string
}

export interface CoastalWaveTideTransfer {
  readonly node: string
  readonly port: 'waterLevels'
  readonly adapter: 'tide-to-coastal-wave'
  readonly parameters: { readonly facilityId: string }
}

export type GeodesicCoastalWaveInput = Omit<CoastalWaveInput, 'depthProfile'> & {
  readonly depthProfile: readonly { readonly latitudeDeg: number; readonly longitudeDeg: number; readonly depthM: number }[]
}

export interface CoastalWaveBerthTransfer {
  readonly node: string
  readonly port: 'tidalWave'
  readonly adapter: 'coastal-wave-to-berth'
  readonly parameters: { readonly transectId: string; readonly stationId: string; readonly maximumRegularWaveHeightM: number }
}

export interface SatelliteSolarIllumination {
  readonly ephemerisSha256: string
  readonly stepSeconds?: number
  readonly array?: { readonly areaM2: number; readonly efficiency: number }
}

export interface SpacecraftThermalInput {
  readonly schemaVersion: 1
  readonly satelliteId: string
  readonly body: {
    readonly heatCapacityJK: number
    readonly initialTemperatureK: number
    readonly absorbingAreaM2: number
    readonly solarAbsorptivity: number
    readonly radiatingAreaM2: number
    readonly infraredEmissivity: number
    readonly sinkTemperatureK: number
    readonly internalHeatW: number
    readonly otherEnvironmentHeatW?: number
  }
  readonly forcing?: {
    readonly periodSeconds: number
    readonly lastDurationSeconds: number
    readonly irradianceWPerM2: readonly number[]
  }
  readonly thermostat?: {
    readonly startAtOrBelowK: number
    readonly stopAtOrAboveK: number
    readonly ratedElectricalPowerW: number
    readonly thermalEfficiency: number
    readonly initialOn?: boolean
  }
}

export interface OrbitIrradianceThermalTransfer {
  readonly node: string
  readonly port: 'irradiance'
  readonly adapter: 'orbit-irradiance-to-thermal'
  readonly parameters: { readonly periodSeconds: number }
}

export interface SpacecraftHeaterBatteryTransfer {
  readonly node: string
  readonly port: 'heaterLoad'
  readonly adapter: 'spacecraft-heater-to-battery'
  readonly parameters: { readonly satelliteId: string; readonly busEfficiency: number; readonly basePowerW?: number }
}

export interface SpacecraftCutoffThermalTransfer {
  readonly node: string
  readonly port: 'supply'
  readonly adapter: 'spacecraft-cutoff-to-thermal'
  readonly parameters: Readonly<Record<string, never>>
}

export type SpacecraftSharedBusTransfer =
  { readonly node: string; readonly port: 'arrayPower'; readonly adapter: 'orbit-array-to-shared-bus';
    readonly parameters: { readonly satelliteId: string; readonly periodSeconds: number; readonly basePowerW: number;
      readonly solarBusEfficiency: number; readonly loadBusEfficiency: number } } |
  { readonly node: string; readonly port: 'heaterLoad'; readonly adapter: 'spacecraft-heater-to-shared-bus';
    readonly parameters: { readonly satelliteId: string } }

export interface BatterySelectionTransfer {
  readonly node: string
  readonly port: 'selectedPack'
  readonly adapter: 'battery-selection-to-battery'
  readonly parameters: Readonly<Record<string, never>>
}

export interface OrbitArrayBatteryTransfer {
  readonly node: string
  readonly port: 'arrayPower'
  readonly adapter: 'orbit-array-to-battery'
  readonly parameters: {
    readonly satelliteId: string
    readonly periodSeconds: number
    readonly loadW: number | readonly number[]
    readonly solarBusEfficiency: number
  }
}

export interface MushroomRoomInput {
  readonly schemaVersion: 1
  readonly facilityId: string
  readonly startAt: string
  readonly stepSeconds: number
  readonly envelope: { readonly dryAirKg: number; readonly heatCapacityJK: number;
    readonly conductanceWK: number; readonly pressurePa: number }
  readonly initial: { readonly temperatureC: number; readonly co2Ppm: number } & (
    { readonly relativeHumidity: number; readonly humidityRatio?: never } |
    { readonly humidityRatio: number; readonly relativeHumidity?: never }
  )
  readonly fan: { readonly dryAirDensityKgM3: number; readonly pressureRisePa: number; readonly efficiency: number }
  readonly batches: readonly {
    readonly id: string; readonly speciesId: 'oyster-mushroom' | 'wood-ear'
    readonly firstInterval: number; readonly endInterval: number
    readonly sensibleHeatW: number; readonly waterVaporKgHour: number; readonly co2KgHour: number
  }[]
  readonly intervals: readonly {
    readonly outdoorTemperatureC: number; readonly outdoorRelativeHumidity: number; readonly outdoorCO2Ppm: number
    readonly fanDryAirKgS: number; readonly naturalDryAirKgS?: number
    readonly fanPowerLimitW?: number; readonly sensibleEquipmentW?: number; readonly solarGainW?: number
  }[]
}

export type MushroomRoomResumeInput = Omit<MushroomRoomInput, 'initial'>

export type MushroomRoomWeatherInput = Omit<MushroomRoomInput, 'intervals'> & {
  readonly intervals: readonly Omit<MushroomRoomInput['intervals'][number],
    'outdoorTemperatureC' | 'outdoorRelativeHumidity' | 'solarGainW'>[]
}

export interface SoftIndentationInput {
  readonly schemaVersion: 1
  readonly sampleId: string
  readonly sample: {
    readonly sizeM: readonly [number, number, number]
    readonly grid: readonly [number, number, number]
    readonly baseCenterM?: readonly [number, number, number]
    readonly youngPa: number
    readonly poisson: number
    readonly densityKgM3: number
    readonly dampingSeconds: number
    readonly contactRadiusM: number
  }
  readonly indenter: {
    readonly radiusM: number
    readonly initialClearanceM: number
    readonly friction: number
    readonly offsetXYM?: readonly [number, number]
  } & ({readonly shape: 'sphere'; readonly heightM?: never} |
       {readonly shape: 'cylinder'; readonly heightM: number})
  readonly stepSeconds: number
  readonly sampleEverySteps: number
  readonly segments: readonly { readonly steps: number; readonly indentationM: number }[]
}

export type MyoHubElbowMuscle = 'TRIlong' | 'TRIlat' | 'TRImed' | 'BIClong' | 'BICshort' | 'BRA'

export interface MyoHubElbowInput {
  readonly schemaVersion: 1
  readonly elbowId: string
  readonly initialAngleRad: number
  readonly initialVelocityRadS?: number
  readonly initialActivations?: Readonly<Partial<Record<MyoHubElbowMuscle, number>>>
  readonly sampleEverySteps: number
  readonly segments: readonly {
    readonly steps: number
    readonly controls: Readonly<Partial<Record<MyoHubElbowMuscle, number>>>
    readonly externalTorqueNm?: number
  }[]
}

export interface MyoHubElbowMotionPoint {
  readonly timeSeconds: number
  readonly angleRad: number
  readonly velocityRadS: number
  readonly accelerationRadS2: number
}

export type MyoHubElbowInverseInput = {
  readonly schemaVersion: 1
  readonly elbowId: string
  readonly activations?: Readonly<Partial<Record<MyoHubElbowMuscle, number>>>
} & (
  { readonly samples: readonly MyoHubElbowMotionPoint[]; readonly waypoints?: never; readonly samplePeriodSeconds?: never } |
  { readonly waypoints: readonly MyoHubElbowMotionPoint[]; readonly samplePeriodSeconds: number; readonly samples?: never }
)

/** Inverse input when the workflow supplies the archived motion via resultFrom. */
export interface MyoHubElbowReplayInput {
  readonly schemaVersion: 1
  readonly elbowId: string
}

export interface MyoHubElbowReplayTransfer {
  readonly node: string
  readonly port: 'kinematics'
  readonly adapter: 'elbow-forward-to-inverse'
  readonly parameters: Readonly<Record<string, never>> | { readonly firstFrame: number; readonly frameCount: number }
}

export type ForestrySolverId = 'forest-stock' | 'forest-stock-change' | 'sawmill' | 'wood-kiln'

export interface ForestInventory {
  readonly schemaVersion: 1
  readonly standId: string
  readonly inventoryDate: string
  readonly areaHa: number
  readonly fia: {
    readonly region: number
    readonly forest: number
    readonly district: number
    readonly ecoRegion: string
  }
  readonly trees: readonly {
    readonly id: string
    readonly fiaSpeciesCode: number
    readonly dbhCm: number
    readonly heightM: number
    readonly expansionFactor?: number
  }[]
}

export interface SpeciesCatalogEntry {
  readonly id: string
  readonly name: string
  readonly group: 'field' | 'orchard' | 'vegetable' | 'perennial' | 'fungus' | 'animal'
  readonly model: 'aquacrop' | 'parameter-pack' | 'cohort' | 'specialized'
  readonly preset?: string
}

export interface WorldObservation {
  readonly id: string
  readonly assetId: string
  readonly quantity: string
  readonly unit: string
  readonly value: number
  readonly observedAt: string
  readonly provenance: { readonly kind: 'measured' | 'synthetic'; readonly source: string }
}

export interface ProjectWorld {
  readonly schemaVersion: 1
  readonly referenceFrame: { readonly type: 'local-cartesian'; readonly origin: string } |
    { readonly type: 'wgs84' }
  readonly assets: readonly { readonly id: string; readonly label: string; readonly kind: string;
    readonly speciesId?: string;
    readonly position?: readonly [number, number, number] }[]
  readonly observations: readonly WorldObservation[]
}

export interface WorldRevision {
  readonly revision: string | null
  readonly world: ProjectWorld | null
}

export interface WorkflowNode {
  readonly id: string
  readonly command: string
  readonly solver?: SolverId
  readonly args?: readonly string[]
  readonly dependsOn?: readonly string[]
  readonly inputFrom?: string
  readonly assetId?: string
  readonly assetBindings?: Readonly<Record<string, string>>
  readonly fieldProbe?: FieldProbeBinding
  readonly observationsFrom?: Readonly<Record<string, string>>
  readonly resultFrom?: ResultTransfer
  readonly resultsFrom?: readonly ResultTransfer[]
}

export type ResultTransfer = HarvestResultTransfer | TankResumeResultTransfer | WaterIrrigationResultTransfer |
  OrbitArrayBatteryTransfer | OrbitIrradianceThermalTransfer | SpacecraftHeaterBatteryTransfer | SpacecraftCutoffThermalTransfer |
  SpacecraftSharedBusTransfer | BatterySelectionTransfer |
  MushroomGridSupplyTransfer | MushroomRoomStateTransfer | MushroomRoomWeatherTransfer | MushroomCondensateTransfer |
  MyoHubElbowReplayTransfer |
  WaterWorldResumeTransfer | FreshwaterTemperatureTransfer | FishCohortOxygenTransfer | PondAeratorSupplyTransfer |
  TrafficArrivalTransfer | PumpEnergyTransfer | ForestStockComparisonTransfer | TimberLoadingTransfer | StationRoadFreightTransfer |
  SawmillIntakeTransfer | SawmillKilnTransfer | WoodKilnSupplyTransfer | OrchardWeatherTransfer | OrchardResumeTransfer |
  OrchardWindSupplyTransfer | OrchardRootZoneTransfer | CircuitBoardHeatTransfer | BoardCircuitTemperatureTransfer |
  ThermalInterlockCircuitTransfer | ManifoldStreamTransfer | PumpOperationTransfer | HydraulicProcessHeatTransfer |
  HydraulicHeatOutletTransfer | HydraulicHeatBufferTransfer | ThermalBufferResumeTransfer | AuxiliaryHeatTransfer |
  TextileClothTransfer | GarmentInspectionTransfer | GarmentProductionTransfer | GarmentRevisionTransfer |
  GarmentRevisionProductionTransfer |
  CalphadCastingCurveTransfer | CastingTemperatureTransfer | RailStationTransfer | RailCrowdTransfer | FieldWeatherTransfer |
  HydraulicOutletTransfer | ElectricalLoadTransfer | GridLoadTransfer | SharedGridLoadTransfer | BatteryCutoffTransfer | MarineArrivalTransfer |
  FlightAirportArrivalTransfer | AirportStandGridTransfer | DriveCycleTransfer |
  VehicleChargingTransfer | ChargingGridSupplyTransfer | ExchangerStreamTransfer | GeologyGridTransfer | DigitalThresholdTransfer |
  TextileFinishingTransfer | ColdReceivingTransfer | ColdGridSupplyTransfer | RescueResponseTransfer | MillingGridSupplyTransfer |
  MineralGridSupplyTransfer | MineralBufferResumeTransfer | DewateringMineralTransfer | CohortBarnTransfer |
  BarnGridSupplyTransfer | BarnStateResumeTransfer | StormwaterRoadTransfer | StormwaterSurfaceTransfer | DemSurfaceTransfer |
  SurfacePumpGridTransfer | StormwaterPumpGridTransfer | FoodThermalGridSupplyTransfer | FoodThermalColdStorageTransfer |
  ColdCargoStorageTransfer | ColdLoadBatteryTransfer | BatteryColdStorageTransfer | RouteColdStorageTransfer |
  RoadWeatherColdStorageTransfer | WeatherSolarTransfer | SolarGridTransfer | WeatherWindTransfer | WindGridTransfer |
  HydraulicGridSupplyTransfer | ChlorideIrrigationTransfer | SoilRechargeTransfer | TideBerthTransfer | CoastalWaveTideTransfer | CoastalWaveBerthTransfer |
  ShoreStationTransfer | ShoreGridSupplyTransfer | QuayCraneStationTransfer | QuayCraneGridTransfer | CraneCargoYardTransfer |
  RailLoadingTransfer | RailFreightDeliveryTransfer | RailGridSupplyTransfer | RailFleetGridSupplyTransfer | CrowdRailDwellTransfer

export interface CrowdRailDwellTransfer {
  readonly node: string
  readonly port: 'clearance'
  readonly adapter: 'crowd-clearance-to-rail-dwell'
  readonly parameters: { readonly stationId: string; readonly clearanceMarginSeconds: number }
}

export interface RailFleetGridSupplyTransfer {
  readonly node: string
  readonly port: 'railFleetSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-rail-fleet'
  readonly parameters: Readonly<Record<string, never>>
}

export interface RailGridSupplyTransfer {
  readonly node: string
  readonly port: 'railSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-rail'
  readonly parameters: Readonly<Record<string, never>>
}

export interface RailLoadingTransfer {
  readonly node: string
  readonly port: 'stationService'
  readonly adapter: 'station-service-to-rail-loading'
  readonly parameters: { readonly facilityId: string; readonly stationId: string; readonly jobIds: readonly string[];
    readonly payloadCapacityKg: number; readonly loadingSeconds: number; readonly destinationFacilityId: string }
}

export interface RailFreightDeliveryTransfer {
  readonly node: string
  readonly port: 'freightDelivery'
  readonly adapter: 'rail-freight-to-operations'
  readonly parameters: { readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[] }
}

export interface QuayCraneStationTransfer {
  readonly node: string
  readonly port: 'stationService'
  readonly adapter: 'station-service-to-quay-crane'
  readonly parameters: Readonly<Record<string, never>>
}

export interface QuayCraneGridTransfer {
  readonly node: string
  readonly port: 'quayCraneSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-quay-crane'
  readonly parameters: Readonly<Record<string, never>>
}

export interface CraneCargoYardTransfer {
  readonly node: string
  readonly port: 'cargoRelease'
  readonly adapter: 'crane-cargo-to-yard'
  readonly parameters: { readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[] }
}

export interface ShoreStationTransfer {
  readonly node: string
  readonly port: 'stationService'
  readonly adapter: 'station-service-to-shore-power'
  readonly parameters: Readonly<Record<string, never>>
}

export interface ShoreGridSupplyTransfer {
  readonly node: string
  readonly port: 'shoreSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-shore-power'
  readonly parameters: Readonly<Record<string, never>>
}

export interface TideBerthTransfer {
  readonly node: string
  readonly port: 'waterLevels'
  readonly adapter: 'tide-to-berth'
  readonly parameters: {
    readonly datum: string
    readonly stationId: string
    readonly chartedDepthM: number
    readonly underKeelClearanceM: number
    readonly maneuverSeconds: number
  }
}

export interface SoilRechargeTransfer {
  readonly node: string
  readonly port: 'soilChloride'
  readonly adapter: 'soil-chloride-to-groundwater'
  readonly parameters: {
    readonly fieldId: string
    readonly areaM2: number
    readonly cells: readonly { readonly row: number; readonly column: number; readonly fraction: number }[]
  }
}

export interface ChlorideIrrigationTransfer {
  readonly node: string
  readonly port: 'chlorideDelivery'
  readonly adapter: 'chloride-to-irrigation'
  readonly parameters: { readonly junctionId: string; readonly areaM2: number }
}

export interface HydraulicGridSupplyTransfer {
  readonly node: string
  readonly port: 'hydraulicSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-hydraulic'
  readonly parameters: Readonly<Record<string, never>>
}

export interface WeatherWindTransfer {
  readonly node: string
  readonly port: 'siteWeather'
  readonly adapter: 'weather-to-wind-power'
  readonly parameters: { readonly frameId: string; readonly siteId: string }
}

export interface WindGridTransfer {
  readonly node: string
  readonly port: 'generation'
  readonly adapter: 'wind-generation-to-grid'
  readonly parameters: { readonly generatorId: string; readonly windId: string }
}

export interface WeatherSolarTransfer {
  readonly node: string
  readonly port: 'siteWeather'
  readonly adapter: 'weather-to-solar-pv'
  readonly parameters: { readonly frameId: string; readonly siteId: string }
}

export interface SolarGridTransfer {
  readonly node: string
  readonly port: 'generation'
  readonly adapter: 'pv-generation-to-grid'
  readonly parameters: { readonly generatorId: string; readonly pvId: string }
}

export interface RoadWeatherColdStorageTransfer {
  readonly node: string
  readonly port: 'siteWeather'
  readonly adapter: 'road-weather-to-cold-storage'
  readonly parameters: {
    readonly frameId: string
    readonly roads: Readonly<Record<string, { readonly siteId: string; readonly effectiveSolarAreaM2: number }>>
  }
}

export interface RouteColdStorageTransfer {
  readonly node: string
  readonly port: 'driveCycles'
  readonly adapter: 'route-to-cold-storage'
  readonly parameters: {
    readonly vehicleId: string
    readonly trafficStartMs: number
    readonly roads: Readonly<Record<string, {
      readonly ambientK: number
      readonly ambientRH: number
      readonly solarAbsorbedW: number
      readonly speedExchangeWKPerMps?: number
    }>>
  }
}

export interface ColdLoadBatteryTransfer {
  readonly node: string
  readonly port: 'batteryLoad'
  readonly adapter: 'cold-load-to-battery'
  readonly parameters: { readonly busEfficiency: number }
}

export interface BatteryColdStorageTransfer {
  readonly node: string
  readonly port: 'supply'
  readonly adapter: 'battery-supply-to-cold-storage'
  readonly parameters: Readonly<Record<string, never>>
}

export interface FoodThermalColdStorageTransfer {
  readonly node: string
  readonly port: 'thermal'
  readonly adapter: 'food-thermal-to-cold-storage'
  readonly parameters: { readonly transferDelaySeconds: number; readonly doorOpenSeconds: number;
    readonly doorDryAirKgS: number; readonly airToCargoWKPerKg: number; readonly reportAboveK: number }
}

export interface ColdCargoStorageTransfer {
  readonly node: string
  readonly port: 'temperatures'
  readonly adapter: 'cold-cargo-to-storage'
  readonly parameters: FoodThermalColdStorageTransfer['parameters'] & {
    readonly originStoreId: string
    readonly cargoId: string
  }
}

export interface FoodThermalGridSupplyTransfer {
  readonly node: string
  readonly port: 'foodThermalSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-food-thermal'
  readonly parameters: Readonly<Record<string, never>>
}

export interface StormwaterPumpGridTransfer {
  readonly node: string
  readonly port: 'stormwaterPumpSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-stormwater-pumps'
  readonly parameters: Readonly<Record<string, never>>
}

export interface SurfacePumpGridTransfer {
  readonly node: string
  readonly port: 'surfacePumpSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-surface-pumps'
  readonly parameters: Readonly<Record<string, never>>
}

export interface DemSurfaceTransfer {
  readonly node: string
  readonly port: 'elevations'
  readonly adapter: 'dem-to-surface' | 'dem-to-stormwater'
  readonly parameters: { readonly terrainId: string }
}

export interface StormwaterSurfaceTransfer {
  readonly node: string
  readonly port: 'overflow'
  readonly adapter: 'stormwater-overflow-to-surface'
  readonly parameters: { readonly networkId: string }
}

export interface StormwaterRoadTransfer {
  readonly node: string
  readonly port: 'ponding' | 'surfacePonding'
  readonly adapter: 'stormwater-to-road-speed'
  readonly parameters: { readonly networkId: string;
    readonly roads: readonly { readonly roadId: string; readonly junctionId: string;
      readonly minimumPondedM: number; readonly speedMps: number }[] }
}

export interface BarnStateResumeTransfer {
  readonly node: string
  readonly port: 'state'
  readonly adapter: 'barn-state-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface MushroomGridSupplyTransfer {
  readonly node: string
  readonly port: 'mushroomRoomSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-mushroom-room'
  readonly parameters: Readonly<Record<string, never>>
}

export interface MushroomRoomStateTransfer {
  readonly node: string
  readonly port: 'state'
  readonly adapter: 'mushroom-room-state-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface MushroomRoomWeatherTransfer {
  readonly node: string
  readonly port: 'siteWeather'
  readonly adapter: 'site-weather-to-mushroom-room'
  readonly parameters: {readonly solarGainAreaM2?: number}
}

export interface MushroomCondensateTransfer {
  readonly node: string
  readonly port: 'condensate'
  readonly adapter: 'mushroom-condensate-to-tank'
  readonly parameters: {readonly facilityId: string; readonly captureFraction: number; readonly liquidDensityKgM3: number}
}

export interface BarnGridSupplyTransfer {
  readonly node: string
  readonly port: 'barnSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-barn'
  readonly parameters: { readonly fanModel?: 'constant-pressure' | 'fan-affinity' }
}

export interface CohortBarnTransfer {
  readonly node: string
  readonly port: 'occupancy'
  readonly adapter: 'cohort-to-barn'
  readonly parameters: { readonly dayOffset: number; readonly dayStartSeconds?: number }
}

export interface RescueResponseTransfer {
  readonly node: string
  readonly port: 'rescueResponses'
  readonly adapter: 'rescue-to-operations'
  readonly parameters: {
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[]
  }
}

export interface MarineArrivalTransfer {
  readonly node: string
  readonly port: 'arrivals'
  readonly adapter: 'voyage-to-berth'
  readonly parameters: {
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[]
  }
}

export interface FlightAirportArrivalTransfer {
  readonly node: string
  readonly port: 'airportArrival'
  readonly adapter: 'flight-arrival-to-airport'
  readonly parameters: {
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[]
  }
}

export interface BatteryCutoffTransfer {
  readonly node: string
  readonly port: 'supply'
  readonly adapter: 'battery-cutoff-to-network'
  readonly parameters: Readonly<Record<string, never>>
}

export interface ElectricalLoadTransfer {
  readonly node: string
  readonly port: 'electricalLoad'
  readonly adapter: 'electrical-load-to-battery'
  readonly parameters: { readonly busEfficiency: number }
}

export interface GridLoadTransfer {
  readonly node: string
  readonly port: 'electricalLoad' | 'powerReservation'
  readonly adapter: 'electrical-load-to-grid'
  readonly parameters: { readonly busId: string }
}

export interface SharedGridLoadTransfer {
  readonly node: string
  readonly port: 'electricalLoad' | 'powerReservation'
  readonly adapter: 'electrical-load-to-shared-grid'
  readonly parameters: {
    readonly busId: string
    readonly priority: number
    readonly priorityWindows?: readonly {
      readonly startSeconds: number
      readonly endSeconds: number
      readonly priority: number
    }[]
  }
}

export interface AirportStandGridTransfer {
  readonly node: string
  readonly port: 'stationService'
  readonly adapter: 'airport-stand-to-grid'
  readonly parameters: {
    readonly airportId: string
    readonly stationId: string
    readonly busId: string
    readonly powerPerAircraftKW: number
  }
}

export interface DriveCycleTransfer {
  readonly node: string
  readonly port: 'driveCycles'
  readonly adapter: 'drive-cycle-to-vehicle'
  readonly parameters: Readonly<Record<string, never>>
}

export interface VehicleChargingTransfer {
  readonly node: string
  readonly port: 'energy'
  readonly adapter: 'vehicle-arrival-to-charging'
  readonly parameters: { readonly maxInputW: number }
}

export interface ChargingGridSupplyTransfer {
  readonly node: string
  readonly port: 'chargingSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-charging'
  readonly parameters: Readonly<Record<string, never>>
}

export interface ExchangerStreamTransfer {
  readonly node: string
  readonly port: 'outlets'
  readonly adapter: 'stream-to-hot-inlet' | 'stream-to-cold-inlet'
  readonly parameters: { readonly outlet: 'hot' | 'cold' }
}

export interface GeologyGridTransfer {
  readonly node: string
  readonly port: 'layerGrid'
  readonly adapter: 'geology-grid-to-groundwater'
  readonly parameters: Readonly<Record<string, never>>
}

export interface DigitalThresholdTransfer {
  readonly node: string
  readonly port: 'thresholds'
  readonly adapter: 'thresholds-to-logic'
  readonly parameters: Readonly<Record<string, never>>
}

export interface TextileFinishingTransfer {
  readonly node: string
  readonly port: 'batchRelease'
  readonly adapter: 'textile-batch-to-finishing'
  readonly parameters: {
    readonly maximumMoisture: number
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[]
  }
}

export interface ColdReceivingTransfer {
  readonly node: string
  readonly port: 'stationService'
  readonly adapter: 'station-service-to-cold-storage'
  readonly parameters: {
    readonly facilityId: string
    readonly stationId: string
    readonly doorDryAirKgS: number
    readonly cargo: { readonly initialK: number; readonly cpJKgK: number; readonly airToCargoWKPerKg: number; readonly reportAboveK: number }
  }
}

export interface ColdGridSupplyTransfer {
  readonly node: string
  readonly port: 'coldStorageSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-cold-storage'
  readonly parameters: { readonly maxInputW?: number }
}

export interface MillingGridSupplyTransfer {
  readonly node: string
  readonly port: 'millingSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-milling'
  readonly parameters: { readonly minimumSpeedScale?: number }
}

export interface MineralGridSupplyTransfer {
  readonly node: string
  readonly port: 'mineralSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-mineral'
  readonly parameters: Readonly<Record<string, never>>
}

export interface MineralBufferResumeTransfer {
  readonly node: string
  readonly port: 'returnBuffer'
  readonly adapter: 'mineral-buffer-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface DewateringMineralTransfer {
  readonly node: string
  readonly port: 'balance'
  readonly adapter: 'dewatering-to-mineral'
  readonly parameters: { readonly domainId: string; readonly wellIds: readonly string[]; readonly usableFraction: number }
}

export interface HydraulicOutletTransfer {
  readonly node: string
  readonly port: 'outletDelivery'
  readonly adapter: 'outlet-to-irrigation' | 'outlet-to-irrigation-availability'
  readonly parameters: { readonly junctionId: string; readonly areaM2: number }
}

export interface FieldWeatherTransfer {
  readonly node: string
  readonly port: 'cropWeather'
  readonly adapter: 'weather-to-aquacrop'
  readonly parameters: Readonly<Record<string, never>>
}

export interface RailCrowdTransfer {
  readonly node: string
  readonly port: 'stationEvents'
  readonly adapter: 'rail-to-crowd' | 'rail-fleet-to-crowd'
  readonly parameters: { readonly entranceId: string; readonly exitId: string;
    readonly passengersByTrain: Readonly<Record<string, number>>; readonly alightingDelaySeconds: number }
}

export interface RailStationTransfer {
  readonly node: string
  readonly port: 'stationEvents'
  readonly adapter: 'rail-stop-to-operations' | 'rail-fleet-to-operations'
  readonly parameters: { readonly releaseOn: 'arrival' | 'departure';
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[] }
}

export interface CalphadCastingCurveTransfer {
  readonly node: string
  readonly port: 'castingCurve'
  readonly adapter: 'calphad-liquid-curve'
  readonly parameters: { readonly materialId: string }
}

export interface CastingTemperatureTransfer {
  readonly node: string
  readonly port: 'temperature'
  readonly adapter: 'casting-temperature-to-structure'
  readonly parameters: Readonly<Record<string, never>>
}

export interface PumpEnergyTransfer {
  readonly node: string
  readonly port: 'pumpEnergy'
  readonly adapter: 'pump-energy-to-battery'
  readonly parameters: { readonly busEfficiency: number; readonly windowsPerPeriod: number }
}

export interface TrafficArrivalTransfer {
  readonly node: string
  readonly port: 'arrivals'
  readonly adapter: 'arrivals-to-operations'
  readonly parameters: {
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[]
  }
}

export interface FishCohortOxygenTransfer {
  readonly node: string
  readonly port: 'aquaticLoad'
  readonly adapter: 'fish-cohort-to-oxygen'
  readonly parameters: {
    readonly cohortId: string
    readonly respirationGPerKgHour: number
    readonly feedRelatedOxygenGPerKg: number
    readonly feedingStartSeconds: number
    readonly feedingDurationSeconds: number
  }
}

export interface PondAeratorSupplyTransfer {
  readonly node: string
  readonly port: 'pondAeratorSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-pond-aerator'
  readonly parameters: Readonly<Record<string, never>>
}

export interface ForestStockComparisonTransfer {
  readonly node: string
  readonly port: 'stock'
  readonly adapter: 'forest-opening-stock' | 'forest-closing-stock'
  readonly parameters: Readonly<Record<string, never>>
}

export interface TimberLoadingTransfer {
  readonly node: string
  readonly port: 'stock'
  readonly adapter: 'forest-stock-to-timber-loading'
  readonly parameters: {
    readonly standId: string
    readonly selection: readonly {
      readonly treeId: string
      readonly stemCount: number
      readonly dryDensityKgPerGreenM3: number
      readonly moistureDryBasis: number
    }[]
    readonly maxPayloadKg: number
    readonly arrivalSeconds: number
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[]
  }
}

export interface StationRoadFreightTransfer {
  readonly node: string
  readonly port: 'stationService'
  readonly adapter: 'station-service-to-road-freight'
  readonly parameters: {
    readonly sourceFacilityId: string
    readonly stationId: string
    readonly destinationFacilityId: string
    readonly route: readonly string[]
    readonly maxPayloadKg: number
  }
}

export interface SawmillIntakeTransfer {
  readonly node: string
  readonly port: 'stationService'
  readonly adapter: 'station-service-to-sawmill'
  readonly parameters: Readonly<Record<string, never>>
}

export interface SawmillKilnTransfer {
  readonly node: string
  readonly port: 'recovery'
  readonly adapter: 'sawmill-recovery-to-kiln'
  readonly parameters: Readonly<Record<string, never>>
}

export interface WoodKilnSupplyTransfer {
  readonly node: string
  readonly port: 'woodKilnSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-wood-kiln'
  readonly parameters: { readonly minimumDryingTemperatureC?: number }
}

export interface OrchardWeatherTransfer {
  readonly node: string
  readonly port: 'siteWeather'
  readonly adapter: 'site-weather-to-orchard'
  readonly parameters: Readonly<Record<string, never>>
}

export interface OrchardResumeTransfer {
  readonly node: string
  readonly port: 'checkpoint'
  readonly adapter: 'orchard-state-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface OrchardWindSupplyTransfer {
  readonly node: string
  readonly port: 'orchardWindSupply' | 'sharedSupply'
  readonly adapter: 'grid-supply-to-orchard-wind'
  readonly parameters: Readonly<Record<string, never>>
}

export interface CircuitBoardHeatTransfer {
  readonly node: string
  readonly port: 'resistorHeat'
  readonly adapter: 'circuit-heat-to-board'
  readonly parameters: { readonly nodesByResistor: Readonly<Record<string, string>> }
}

export interface BoardCircuitTemperatureTransfer {
  readonly node: string
  readonly port: 'thermal'
  readonly adapter: 'board-temperature-to-circuit'
  readonly parameters: { readonly resistors: readonly {
    readonly resistorId: string
    readonly thermalNodeId: string
    readonly referenceTemperatureC: number
    readonly coefficientPerK: number
  }[] }
}

export interface ThermalInterlockCircuitTransfer {
  readonly node: string
  readonly port: 'interlock'
  readonly adapter: 'thermal-interlock-to-circuit'
  readonly parameters: {
    readonly sourceIds: readonly string[]
    readonly transitionSeconds: number
    readonly seriesSwitch?: { readonly onResistanceOhm: number; readonly offResistanceOhm: number }
  }
}

export type ManifoldStreamTransfer =
  | { readonly node: string; readonly port: 'outlets'; readonly adapter: 'exchanger-outlet-to-manifold';
      readonly parameters: { readonly outlet: 'hot' | 'cold'; readonly inlet: string } }
  | { readonly node: string; readonly port: 'outlets'; readonly adapter: 'manifold-branch-to-inlet';
      readonly parameters: { readonly branch: string; readonly inlet: string } }
  | { readonly node: string; readonly port: 'outlets';
      readonly adapter: 'manifold-branch-to-hot-inlet' | 'manifold-branch-to-cold-inlet';
      readonly parameters: { readonly branch: string } }

export type PumpOperationTransfer =
  | { readonly node: string; readonly port: 'fluidPumpSupply' | 'sharedSupply'; readonly adapter: 'grid-supply-to-fluid-pump';
      readonly parameters: Readonly<Record<string, never>> }
  | { readonly node: string; readonly port: 'pumpProfile'; readonly adapter: 'pump-window-to-hot-inlet' | 'pump-window-to-cold-inlet';
      readonly parameters: { readonly windowIndex: number; readonly minimumPressurePa: number } }

export interface HydraulicProcessHeatTransfer {
  readonly node: string
  readonly port: 'processFlow'
  readonly adapter: 'hydraulic-process-to-heat'
  readonly parameters: {
    readonly networkId: string
    readonly junctionId: string
    readonly offsetSeconds?: number
    readonly durationSeconds?: number
  }
}

export interface HydraulicHeatOutletTransfer {
  readonly node: string
  readonly port: 'heat'
  readonly adapter: 'hydraulic-heat-interval-to-hot-inlet' | 'hydraulic-heat-interval-to-cold-inlet'
  readonly parameters: { readonly intervalIndex: number; readonly outlet: 'hot' | 'cold' }
}

export interface HydraulicHeatBufferTransfer {
  readonly node: string
  readonly port: 'heat'
  readonly adapter: 'hydraulic-heat-to-buffer'
  readonly parameters: { readonly recoveryFraction: number }
}

export interface ThermalBufferResumeTransfer {
  readonly node: string
  readonly port: 'checkpoint'
  readonly adapter: 'thermal-buffer-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export type AuxiliaryHeatTransfer =
  | { readonly node: string; readonly port: 'heatShortfall'; readonly adapter: 'buffer-shortfall-to-auxiliary-heat';
      readonly parameters: { readonly bufferId: string } }
  | { readonly node: string; readonly port: 'auxiliaryHeatSupply' | 'sharedSupply'; readonly adapter: 'grid-supply-to-auxiliary-heat';
      readonly parameters: Readonly<Record<string, never>> }

export interface GarmentInspectionTransfer {
  readonly node: string
  readonly port: 'garment'
  readonly adapter: 'garment-to-inspection'
  readonly parameters: Readonly<Record<string, never>>
}

export interface GarmentInspectionLimits {
  readonly maximumTensileStrain: number
  readonly maximumCompressiveStrain: number
  readonly maximumFinalSeamGapM: number
  readonly maximumPeakSeamReactionN: number
}

export interface GarmentRevisionTransfer {
  readonly node: string
  readonly port: 'inspection'
  readonly adapter: 'garment-baseline-inspection' | 'garment-candidate-inspection'
  readonly parameters: Readonly<Record<string, never>>
}

export interface GarmentRevisionInput {
  readonly schemaVersion: 1
  readonly garmentId: string
  readonly baselineRevision: string
  readonly candidateRevision: string
}

export interface GarmentProductionTransfer {
  readonly node: string
  readonly port: 'inspection'
  readonly adapter: 'garment-inspection-to-production'
  readonly parameters: {
    readonly garmentId: string
    readonly sampleId: string
    readonly readyAtSeconds: number
    readonly passRecipe: readonly {readonly station: string; readonly durationSeconds: number}[]
    readonly failRecipe: readonly {readonly station: string; readonly durationSeconds: number}[]
  }
}

export interface GarmentRevisionProductionTransfer {
  readonly node: string
  readonly port: 'revision'
  readonly adapter: 'garment-revision-to-production'
  readonly parameters: GarmentProductionTransfer['parameters'] & { readonly candidateRevision: string }
}

export interface GarmentInspectionPolicy {
  readonly schemaVersion: 1
  readonly garmentId: string
  readonly policyId: string
  readonly limits: GarmentInspectionLimits
  readonly panelLimits?: Readonly<Record<string, Partial<Pick<GarmentInspectionLimits,
    'maximumTensileStrain' | 'maximumCompressiveStrain'>>>>
  readonly seamLimits?: Readonly<Record<string, Partial<Pick<GarmentInspectionLimits,
    'maximumFinalSeamGapM' | 'maximumPeakSeamReactionN'>>>>
  readonly requiredSeams?: readonly string[]
  readonly coverage?: { readonly minimumStopSeconds?: number; readonly maximumSampleIntervalSeconds?: number }
}

export interface TextileClothTransfer {
  readonly node: string
  readonly port: 'batchRelease'
  readonly adapter: 'textile-batch-to-cloth'
  readonly parameters: { readonly batchId: string; readonly dryPanelMassKg: number }
}

export type OrchardRootZoneTransfer =
  | { readonly node: string; readonly port: 'cropWeather'; readonly adapter: 'daily-weather-to-orchard-root-zone';
      readonly parameters: Readonly<Record<string, never>> }
  | { readonly node: string; readonly port: 'outletDelivery'; readonly adapter: 'outlet-to-orchard-root-zone';
      readonly parameters: { readonly networkId: string; readonly junctionId: string } }
  | { readonly node: string; readonly port: 'phenology'; readonly adapter: 'phenology-to-orchard-root-zone';
      readonly parameters: { readonly stages: readonly {
        readonly stage: string; readonly basalCropCoefficient: number; readonly soilEvaporationCoefficient: number;
      }[] } }
  | { readonly node: string; readonly port: 'irrigationPlan'; readonly adapter: 'orchard-plan-to-outlet-demand';
      readonly parameters: { readonly orchardId: string; readonly junctionId: string } }

export interface FreshwaterTemperatureTransfer {
  readonly node: string
  readonly port: 'samples'
  readonly adapter: 'freshwater-temperature-to-saturation'
  readonly parameters: Readonly<Record<string, never>>
}

export interface FieldProbeBinding {
  readonly fromNode: string
  readonly field: 'displacement' | 'velocity' | 'acceleration' | 'temperature' | 'damage' | 'miner-damage' |
    'stress-xx' | 'stress-xy' | 'stress-xz' | 'stress-yy' | 'stress-yz' | 'stress-zz'
  readonly meshOrigin: string
  readonly assetIds: readonly string[]
  /** Optional for soft indentation displacement series only. */
  readonly frameWindow?: { readonly firstFrame: number; readonly frameCount: number }
}

export interface WaterWorldResumeTransfer {
  readonly node: string
  readonly port: 'checkpoint'
  readonly adapter: 'water-world-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface WaterIrrigationResultTransfer {
  readonly node: string
  readonly port: 'delivery'
  readonly adapter: 'daily-water-to-irrigation' | 'daily-water-to-irrigation-availability'
  readonly parameters: { readonly areaM2: number }
}

export interface TankResumeResultTransfer {
  readonly node: string
  readonly port: 'checkpoint'
  readonly adapter: 'tank-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface HarvestResultTransfer {
  readonly node: string
  readonly port: 'harvest'
  readonly adapter: 'harvest-batches'
  readonly parameters: {
    readonly seasonIndex: number
    readonly areaHa: number
    readonly batchCapacityKg: number
    readonly arrivalSeconds: number
    readonly recipe: readonly { readonly station: string; readonly durationSeconds: number }[]
  }
}

export type WorkflowNodeSpec = WorkflowNode |
  (Omit<WorkflowNode, 'command' | 'solver'> & { readonly solver: SolverId; readonly command?: never })

export interface WorldScenario {
  readonly world: ProjectWorld
  readonly workflow: { readonly name?: string; readonly nodes: readonly WorkflowNodeSpec[] }
}

export interface ResultBindingReceipt {
  readonly fromNode: string
  readonly sha256: string
  readonly path: string
  readonly port: string
  readonly adapter: string
  readonly schema: string
  readonly sourceArtifacts?: Readonly<Record<string, string>>
  readonly transfer: Readonly<Record<string, string | number | null>>
}

export interface WorkflowJob {
  readonly id: string
  readonly projectId: string
  readonly name: string
  readonly state: JobState
  readonly progress: number
  readonly createdAt: number
  readonly retryOf?: string | null
  readonly worldRevision?: string | null
  readonly scenario?: { readonly keySha256: string; readonly requestSha256: string }
  readonly nodes: readonly (WorkflowNode & {
    readonly state: JobState
    readonly exitCode: number | null
    readonly resultArtifact?: string
    readonly samplesArtifact?: string
    readonly seriesArtifact?: string
    readonly fieldProbeEvidence?: { readonly source: string
      readonly sourceSha256: Readonly<Record<string, string>>
      readonly outputSha256: Readonly<Record<string, string>>
      readonly points: readonly { readonly assetId: string; readonly positionM: readonly [number, number, number] }[]
    }
    readonly inputArtifact?: { readonly fromNode: string; readonly path: string; readonly sha256: string }
    readonly asset?: { readonly id: string; readonly kind: string;
      readonly observations: readonly (WorldObservation & { readonly parameter: string })[] }
    readonly worldAssets?: Readonly<Record<string, { readonly id: string; readonly kind: string }>>
    readonly resultBinding?: ResultBindingReceipt
    readonly resultBindings?: readonly (ResultBindingReceipt & { readonly inputField: string })[]
  })[]
}

export interface PlatformCapabilities {
  readonly version: string
  readonly commands: readonly string[]
  readonly transports: readonly ('rest' | 'websocket')[]
  readonly solvers: readonly {
    id: SolverId
    command: string | null
    maturity: 'production' | 'experimental' | 'adapter-required'
    available: boolean
    label?: string
    devices?: readonly ('cpu' | 'cuda:0')[]
    reason?: string | null
    inputSchema?: string | null
    jsonOption?: string | null
    jsonLabel?: string | null
    jsonRequired?: boolean
    assetKinds?: readonly string[]
    assetInputField?: string | null
    assetSpeciesField?: string | null
    worldAssetRoles?: Readonly<Record<string, { readonly label?: string; readonly kinds: readonly string[]; readonly path: readonly string[] }>>
    worldAssetGroup?: string | null
    observationInputs?: Readonly<Record<string, { readonly quantity: string; readonly unit: string }>>
    resultPorts?: Readonly<Record<string, { readonly schema: string; readonly file: string }>>
    resultAdapters?: Readonly<Record<string, string>>
    resultInputFields?: Readonly<Record<string, string>>
    resultAppendFields?: readonly string[]
  }[]
}

export interface EngineCapabilities {
  engine: 'PanAI Physical World Engine'
  version: string
  meshBoolean: BackendAvailability
  sparseVolumeQuery: BackendAvailability
}

export interface MeshBooleanResult {
  engine: 'PanAI Physical World Engine'
  version: string
  backend: 'cpu'
  operation: MeshBooleanOperation
  mesh: IndexedTriangleMesh
  volume: number
  genus: number
  inputSha256: readonly [string, string]
  outputSha256: string
}

export class PanAIEngineError extends Error {
  constructor(message: string, readonly status?: number, options?: ErrorOptions) {
    super(message, options)
    this.name = 'PanAIEngineError'
  }
}

const endpoint = '/api/panai-engine'
const engineName = 'PanAI Physical World Engine'
const sha256 = /^[0-9a-f]{64}$/

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function signature(value: unknown): value is string {
  return typeof value === 'string' && sha256.test(value)
}

function backend(value: unknown): value is BackendAvailability {
  return value === 'cpu' || value === 'cuda' || value === 'unavailable'
}

function validMesh(value: unknown): value is IndexedTriangleMesh {
  if (!record(value)) return false
  const { positions, indices } = value
  return Array.isArray(positions) && Array.isArray(indices) &&
    (positions.length === 0) === (indices.length === 0) &&
    positions.length % 3 === 0 && indices.length % 3 === 0 &&
    positions.every(Number.isFinite) &&
    indices.every(i => Number.isSafeInteger(i) && i >= 0 && i < positions.length / 3)
}

export class PanAIEngineClient {
  constructor(private readonly fetcher: typeof fetch = globalThis.fetch.bind(globalThis)) {}

  private async request(init: RequestInit): Promise<Record<string, unknown>> {
    let response: Response
    try {
      response = await this.fetcher(endpoint, {
        ...init, credentials: 'same-origin', cache: 'no-store', redirect: 'error',
      })
    } catch (error) {
      if (init.signal?.aborted) throw init.signal.reason ?? error
      throw new PanAIEngineError('PanAI Engine 请求未完成', undefined, { cause: error })
    }
    const data: unknown = await response.json().catch(() => undefined)
    if (init.signal?.aborted) throw init.signal.reason ?? new DOMException('Aborted', 'AbortError')
    if (!response.ok) {
      const reason = record(data) && typeof data.error === 'string'
        ? data.error : 'PanAI Engine 请求未完成'
      throw new PanAIEngineError(reason, response.status)
    }
    if (!record(data) || data.engine !== engineName || typeof data.version !== 'string')
      throw new PanAIEngineError('PanAI Engine 响应格式无效', response.status)
    return data
  }

  async capabilities(options: { signal?: AbortSignal } = {}): Promise<EngineCapabilities> {
    const data = await this.request({ method: 'GET', signal: options.signal })
    if (!backend(data.meshBoolean) || !backend(data.sparseVolumeQuery))
      throw new PanAIEngineError('引擎能力响应无效', 200)
    return {
      engine: engineName, version: data.version as string,
      meshBoolean: data.meshBoolean, sparseVolumeQuery: data.sparseVolumeQuery,
    }
  }

  async meshBoolean(
    operation: MeshBooleanOperation,
    a: IndexedTriangleMesh,
    b: IndexedTriangleMesh,
    options: { signal?: AbortSignal } = {},
  ): Promise<MeshBooleanResult> {
    if (operation !== 'union' && operation !== 'intersection' && operation !== 'subtract')
      throw new TypeError('unsupported mesh Boolean operation')
    const data = await this.request({
      method: 'POST', signal: options.signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ operation, backend: 'cpu', a, b }),
    })
    if (data.backend !== 'cpu' || data.operation !== operation || !validMesh(data.mesh) ||
        typeof data.volume !== 'number' || !Number.isFinite(data.volume) ||
        typeof data.genus !== 'number' || !Number.isSafeInteger(data.genus) ||
        !Array.isArray(data.inputSha256) || data.inputSha256.length !== 2 ||
        !signature(data.inputSha256[0]) || !signature(data.inputSha256[1]) ||
        !signature(data.outputSha256)) {
      throw new PanAIEngineError('网格成果回执无效', 200)
    }
    return {
      engine: engineName, version: data.version as string, backend: 'cpu', operation,
      mesh: data.mesh, volume: data.volume, genus: data.genus,
      inputSha256: [data.inputSha256[0], data.inputSha256[1]], outputSha256: data.outputSha256,
    }
  }
}

/** Client for the project/workflow service started by `panai-physical-world-engine serve`. */
export class PanAIPlatformClient {
  constructor(
    private readonly baseUrl = '/api/v1',
    private readonly fetcher: typeof fetch = globalThis.fetch.bind(globalThis),
  ) {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    let response: Response
    try {
      response = await this.fetcher(this.baseUrl + path, {
        ...init, credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: { 'Content-Type': 'application/json', ...init.headers },
      })
    } catch (error) {
      if (init.signal?.aborted) throw init.signal.reason ?? error
      throw new PanAIEngineError('PanAI Platform 请求未完成', undefined, { cause: error })
    }
    const data: unknown = await response.json().catch(() => undefined)
    if (!response.ok) {
      const reason = record(data) && typeof data.error === 'string' ? data.error : 'PanAI Platform 请求未完成'
      throw new PanAIEngineError(reason, response.status)
    }
    return data as T
  }

  capabilities(options: { signal?: AbortSignal } = {}): Promise<PlatformCapabilities> {
    return this.request('/capabilities', { signal: options.signal })
  }
  projects(options: { signal?: AbortSignal } = {}): Promise<{ projects: readonly { id: string; name: string }[] }> {
    return this.request('/projects', { signal: options.signal })
  }
  species(options: { signal?: AbortSignal } = {}): Promise<{ species: readonly SpeciesCatalogEntry[] }> {
    return this.request('/species', { signal: options.signal })
  }
  createProject(name: string, options: { id?: string; signal?: AbortSignal } = {}) {
    return this.request<{ id: string; name: string }>('/projects', {
      method: 'POST', signal: options.signal, body: JSON.stringify({ id: options.id, name }),
    })
  }
  jobs(options: { signal?: AbortSignal } = {}): Promise<{ jobs: readonly WorkflowJob[] }> {
    return this.request('/jobs', { signal: options.signal })
  }
  job(jobId: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/jobs/' + encodeURIComponent(jobId), { signal: options.signal })
  }
  /** Reuse the same key and scenario to recover the original job after a lost response. */
  submitScenario(scenario: WorldScenario, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/scenarios', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey },
      body: JSON.stringify(scenario),
    })
  }
  /** Return the first terminal state, including failed, blocked, and cancelled jobs. */
  async waitForJob(jobId: string, options: { timeoutMs?: number; pollMs?: number; signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    const { timeoutMs = 900_000, pollMs = 2_000 } = options
    for (const value of [timeoutMs, pollMs]) {
      if (!Number.isSafeInteger(value) || value < 1 || value > 2_147_483_647) {
        throw new RangeError('Expected a positive timer duration in milliseconds')
      }
    }
    const deadline = AbortSignal.timeout(timeoutMs)
    const signal = options.signal ? AbortSignal.any([deadline, options.signal]) : deadline
    while (true) {
      const job = await this.job(jobId, { signal })
      if (['succeeded', 'failed', 'blocked', 'cancelled'].includes(job.state)) return job
      await new Promise<void>((resolve, reject) => {
        signal.throwIfAborted()
        const stop = () => {
          clearTimeout(timer)
          reject(signal.reason)
        }
        const timer = setTimeout(() => {
          signal.removeEventListener('abort', stop)
          resolve()
        }, pollMs)
        signal.addEventListener('abort', stop, { once: true })
      })
    }
  }
  world(projectId: string, options: { revision?: string; signal?: AbortSignal } = {}): Promise<WorldRevision> {
    const suffix = options.revision ? '/' + encodeURIComponent(options.revision) : ''
    return this.request(`/projects/${encodeURIComponent(projectId)}/world${suffix}`, { signal: options.signal })
  }
  saveWorld(projectId: string, world: ProjectWorld, baseRevision: string | null,
            options: { signal?: AbortSignal } = {}): Promise<WorldRevision> {
    return this.request(`/projects/${encodeURIComponent(projectId)}/world`, {
      method: 'PUT', signal: options.signal, body: JSON.stringify({ baseRevision, world }),
    })
  }
  artifactUrl(projectId: string, artifactPath: string): string {
    const encoded = artifactPath.split('/').filter(Boolean).map(encodeURIComponent).join('/')
    return `${this.baseUrl}/projects/${encodeURIComponent(projectId)}/artifacts/${encoded}`
  }
  submit(projectId: string, name: string, nodes: readonly WorkflowNodeSpec[],
         options: { signal?: AbortSignal; worldRevision?: string } = {}) {
    return this.request<WorkflowJob>('/jobs', {
      method: 'POST', signal: options.signal, body: JSON.stringify({ projectId, name, nodes, worldRevision: options.worldRevision }),
    })
  }
  cancel(jobId: string, options: { signal?: AbortSignal } = {}) {
    return this.request<WorkflowJob>(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST', signal: options.signal })
  }
  retry(jobId: string, options: { signal?: AbortSignal } = {}) {
    return this.request<WorkflowJob>(`/jobs/${encodeURIComponent(jobId)}/retry`, { method: 'POST', signal: options.signal })
  }
  events(origin = globalThis.location?.origin): WebSocket {
    if (!origin) throw new PanAIEngineError('WebSocket origin is required')
    const url = new URL('/ws', origin); url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    return new WebSocket(url)
  }
}
