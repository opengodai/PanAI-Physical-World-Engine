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

export type SolverId = 'linear-elasticity' | 'casting-thermal' | 'rigid-body-dynamics' | 'nonlinear' | 'lidar-odometry' | 'marsim' | 'fast-livo2' | 'immesh' | 'balm' | 'gazebo' | 'gazebo-mesh' | 'gaussian-observation' | 'openusd-physics' | 'gazebo-imu' | 'carla' | 'ifc-aster-beam' |
  'contact' | 'structural-dynamics' | 'fatigue' | 'fracture' | 'multiphysics' | 'thermal-load' | 'fluid-structure' | 'field-probe' | 'lidar-map' | 'moose-heat' | 'code-aster-heat' | 'code-aster-structure' |
  'casting-optimization' | 'isaac-sim' | 'isaac-lab' | 'newton' | 'newton-batch' | 'genesis-world' | 'drake' | 'chrono' | 'fmi-tank' | 'coupled-world' | 'sofa-elasticity' | 'physicsnemo-groundwater' |
  'mujoco-playground' | 'cosmos' | 'fmi' | 'sumo' | 'vehicle-energy' | 'ev-charging' | 'rail' | 'rail-fleet' | 'station-crowd' | 'marine-voyage' | 'flight-dynamics' | 'satellite-orbit' | 'building-thermal' | 'power-grid' | 'heat-exchanger' | 'textile-drying' | 'cold-storage' | 'borehole-geology' | 'groundwater' | 'circuit-transient' | 'digital-input' | 'aquacrop' | 'fao56-weather' | 'irrigation-search' | 'operations' | 'water-oxygen' | 'animal-cohort' | 'tank-loop' | 'hydraulic-network' | 'water-world' | 'water-world-search' | 'battery' | 'battery-sizing' | 'powered-water' | 'calphad' | 'weather-grid' | 'solar-pv' | 'wind-power' | 'port-tide' | 'shore-power' | 'quay-crane' | 'rail-power-replay' | 'rail-fleet-power-replay' | ForestrySolverId | 'orchard-phenology' | 'orchard-root-zone' | 'board-thermal' | 'fluid-manifold' | 'hydraulic-heat' | 'thermal-buffer' | 'auxiliary-heat' | 'thermal-network' | 'mujoco-cloth' | 'mujoco-garment' | 'garment-inspection' | 'garment-revision' | 'myohub-elbow' | 'myohub-elbow-inverse' | 'soft-indentation' | 'mushroom-room' | 'spacecraft-thermal' | 'coastal-wave' | 'geodesic-coastal-wave'

export interface GazeboImuInput {
  readonly schemaVersion: 1
  readonly assetId: string
  readonly scene: {
    readonly schemaVersion: 1
    readonly dtSeconds: number
    readonly steps: number
    readonly gravityMps2?: number
    readonly ground?: boolean
    readonly bodies: readonly {
      readonly id: string
      readonly shape: 'box'
      readonly sizeM: readonly [number, number, number]
      readonly positionM: readonly [number, number, number]
      readonly densityKgM3?: number
    }[]
    readonly actions?: readonly {
      readonly step: number
      readonly body: string
      readonly setVelocityMps: readonly [number, number, number]
    }[]
  }
}

export interface IfcAsterBeamInput {
  readonly schemaVersion: 1
  readonly assetId: string
  readonly modelId: string
  readonly frameId: string
  readonly sourceFile: string
  readonly sourceSha256: string
  readonly beamGlobalId: string
  readonly elements: number
  readonly youngPa: number
  readonly poisson: number
  readonly widthM: number
  readonly heightM: number
  readonly tipForceN: readonly [number, number, number]
}

export interface CodeAsterStructureInput {
  readonly schemaVersion: 1
  readonly assetId: string
  readonly modelId: string
  readonly frameId: string
  readonly sourceSha256: string
  readonly deckFile: string
  readonly deckSha256: string
  readonly meshFile: string
  readonly meshSha256: string
}

export interface CodeAsterHeatInput {
  readonly schemaVersion: 1
  readonly assetId: string
  readonly lengthM: number
  readonly widthM: number
  readonly elementsX: number
  readonly elementsY: number
  readonly conductivityWmK: number
  readonly leftTemperatureK: number
  readonly rightTemperatureK: number
}

export interface MooseHeatInput {
  readonly schemaVersion: 1
  readonly assetId: string
  readonly lengthM: number
  readonly elements: number
  readonly diffusivityM2S: number
  readonly initialTemperatureK: number
  readonly leftTemperatureK: number
  readonly rightTemperatureK: number
  readonly probeM: number
  readonly stepSeconds: number
  readonly steps: number
}

export interface LidarMapInput {
  readonly schemaVersion: 1
  readonly assetId: string
  readonly frameId: string
  readonly modelId: string
  readonly sourceFile: string
  readonly sourceSha256: string
  readonly geometryKind: 'point-cloud' | 'triangle-mesh'
  readonly provenance: { readonly kind: 'measured' | 'synthetic'; readonly source: string }
}

export type RosOdometryStamp = { readonly sec: number; readonly nanosec: number } |
  { readonly secs: number; readonly nsecs: number }

export interface LidarOdometryInput {
  readonly schemaVersion: 1
  readonly assetId: string
  readonly frameId: string
  readonly childFrameId: string
  readonly originStamp?: RosOdometryStamp
  readonly provenance: { readonly kind: 'measured' | 'synthetic'; readonly source: string }
  readonly messages: readonly {
    readonly header: {
      readonly frame_id: string
      readonly seq?: number
      readonly stamp: RosOdometryStamp
    }
    readonly child_frame_id: string
    readonly pose: {
      readonly pose: {
        readonly position: { readonly x: number; readonly y: number; readonly z: number }
        readonly orientation: { readonly x: number; readonly y: number; readonly z: number; readonly w: number }
      }
      readonly covariance?: readonly number[]
    }
    readonly twist?: unknown
  }[]
}

export interface PhysicsNeMoGroundwaterInput {
  readonly schemaVersion: 1
  readonly domainId: string
  readonly modelId: string
  readonly maximumRmseM: number
  readonly fallback?: 'reject' | 'native'
}

interface CoastalWaveCase {
  readonly schemaVersion: 1
  readonly transectId: string
  readonly breakingHeightRatio?: number
  readonly datum?: string
  readonly startAt?: string
}

type CoastalWaveForcing =
  | { readonly offshoreWave: { readonly periodSeconds: number; readonly heightM: number; readonly angleFromShoreNormalDeg: number }; readonly offshoreSpectrum?: never }
  | { readonly offshoreWave?: never; readonly offshoreSpectrum: {
      readonly angleFromShoreNormalDeg: number
      readonly bins: readonly { readonly lowerHz: number; readonly upperHz: number; readonly densityM2PerHz: number }[]
    } }

export type CoastalWaveInput = CoastalWaveCase & CoastalWaveForcing & {
  readonly depthProfile: readonly { readonly distanceM: number; readonly depthM: number }[]
}

export interface CoastalWaveTideTransfer {
  readonly node: string
  readonly port: 'waterLevels'
  readonly adapter: 'tide-to-coastal-wave'
  readonly parameters: { readonly facilityId: string }
}

export type GeodesicCoastalWaveInput = CoastalWaveCase & CoastalWaveForcing & {
  readonly depthProfile: readonly { readonly latitudeDeg: number; readonly longitudeDeg: number; readonly depthM: number }[]
}

export interface CoastalSpectrumVoyageTransfer {
  readonly node: string
  readonly port: 'tidalSpectrum'
  readonly adapter: 'coastal-spectrum-to-voyage'
  readonly parameters: {
    readonly transectId: string
    readonly voyageId: string
    readonly legNumber: number
    readonly shorewardNormalBearingDeg: number
  }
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

export interface SofaElasticityInput {
  readonly schemaVersion: 1
  readonly sampleId: string
  readonly positionsM: readonly (readonly [number, number, number])[]
  readonly tetrahedra: readonly (readonly [number, number, number, number])[]
  readonly fixedNodes: readonly number[]
  readonly loadNodes: readonly number[]
  readonly totalForceN: readonly [number, number, number]
  readonly youngPa: number
  readonly poisson: number
  readonly densityKgM3: number
  readonly stepSeconds: number
  readonly steps: number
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

export interface ReplayObservation extends WorldObservation {
  readonly intervalStart?: string
  readonly spaceGlobalId?: string
  readonly designDay?: string
}

type ObservationDataset = {
  readonly worldRevision: string
  readonly originUtc: string
} & (
  | { readonly observations: readonly ReplayObservation[]; readonly observationIds?: never }
  | { readonly observationIds: readonly string[]; readonly observations?: never }
)

export type ObservationReplayRequest = ObservationDataset & { readonly jobId: string; readonly nodeId?: string }
export type ObservationCalibrationRequest = ObservationDataset & {
  readonly searchJobId: string
  readonly trainingIds: readonly string[]
  readonly validationIds: readonly string[]
}

export interface ResidualMetrics {
  readonly count: number
  readonly unit: string
  readonly bias: number
  readonly mae: number
  readonly rmse: number
}

interface ObservationAlignment {
  readonly rows: readonly {
    readonly observation: ReplayObservation
    readonly status: string
    readonly source?: AssetStateSource
    readonly clockEvidence?: string
    readonly unit?: string
    readonly observed?: number
    readonly predicted?: number
    readonly residual?: number
    readonly interval?: AssetStateInterval
    readonly sampleTimeSeconds?: number
    readonly detail?: string
  }[]
  readonly statusCounts: Readonly<Record<string, number>>
  readonly summaries: readonly (ResidualMetrics & {
    readonly assetId: string
    readonly quantity: string
    readonly spaceGlobalId: string | null
    readonly designDay: string | null
  })[]
}

export interface ObservationReplayReceipt extends ObservationAlignment {
  readonly schema: 'panai.observation-replay.v1'
  readonly id: string
  readonly projectId: string
  readonly worldRevision: string
  readonly jobId: string
  readonly nodeId: string | null
  readonly originUtc: string
}

export interface ObservationCalibrationReceipt {
  readonly schema: 'panai.observation-calibration.v1'
  readonly id: string
  readonly projectId: string
  readonly worldRevision: string
  readonly searchJobId: string
  readonly source: BranchRunPlan['source']
  readonly originUtc: string
  readonly trainingIds: readonly string[]
  readonly validationIds: readonly string[]
  readonly observations: readonly ReplayObservation[]
  readonly status: 'calibrated' | 'infeasible' | 'incomplete'
  readonly selectedId: string | null
  readonly baselineId: string
  readonly candidates: readonly {
    readonly id: string
    readonly values: Readonly<Record<string, number>>
    readonly eligible: boolean
    readonly training?: ObservationAlignment
    readonly trainingMetrics?: ResidualMetrics | null
    readonly inputSource?: AssetStateSource
    readonly rank?: number
  }[]
  readonly validation?: Readonly<Record<'baseline' | 'selected', {
    readonly candidateId: string
    readonly alignment: ObservationAlignment
    readonly metrics: ResidualMetrics | null
  }>>
  readonly validationRmseDelta?: number
}

export interface ProjectWorld {
  readonly schemaVersion: 1
  readonly referenceFrame: { readonly type: 'local-cartesian'; readonly origin: string } |
    { readonly type: 'wgs84' }
  readonly assets: readonly { readonly id: string; readonly label: string; readonly kind: string;
    readonly speciesId?: string;
    readonly position?: readonly [number, number, number] }[]
  readonly observations: readonly WorldObservation[]
  readonly relationships?: readonly WorldAssetRelationship[]
  readonly modelBindings?: readonly WorldModelBinding[]
  readonly physicalState?: PhysicalState
}

export type PhysicalStateQuantity =
  | { readonly quantity: 'temperature'; readonly unit: 'K'; readonly value: number }
  | { readonly quantity: 'energy' | 'thermal-energy'; readonly unit: 'J'; readonly value: number }
  | { readonly quantity: 'power'; readonly unit: 'W'; readonly value: number }
  | { readonly quantity: 'mass'; readonly unit: 'kg'; readonly value: number }
  | { readonly quantity: 'volume'; readonly unit: 'm3'; readonly value: number }
  | { readonly quantity: 'pressure'; readonly unit: 'Pa'; readonly value: number }

export interface PhysicalState {
  readonly schemaVersion: 1
  readonly clock: { readonly originUtc: string; readonly elapsedSeconds: number }
  readonly materials: readonly { readonly id: string; readonly label: string;
    readonly densityKgM3?: number; readonly specificHeatJkgK?: number; readonly thermalConductivityWmK?: number }[]
  readonly geometry: readonly (
    { readonly id: string; readonly kind: 'box'; readonly dimensionsM: readonly [number, number, number] } |
    { readonly id: string; readonly kind: 'mesh-reference'; readonly contentSha256: string })[]
  readonly objects: readonly { readonly id: string; readonly materialId?: string;
    readonly geometryId?: string; readonly state: readonly PhysicalStateQuantity[] }[]
}

export interface ThermalNetworkInput {
  readonly schemaVersion: 1
  readonly networkId: string
  readonly physicalState: PhysicalState
  readonly resumeCheckpoint?: BuildingThermalCheckpoint
  readonly stepSeconds: number
  readonly nodes: readonly { readonly id: string; readonly ambientK: number;
    readonly ambientWPerK: number; readonly capacityJPerK?: number }[]
  readonly edges: readonly { readonly sourceId: string; readonly targetId: string;
    readonly conductanceWPerK: number }[]
  readonly forcingW: readonly Readonly<Record<string, number>>[]
  readonly ambientKByWindow?: readonly Readonly<Record<string, number>>[]
  readonly heatInput?: { readonly schema: 'panai.thermal-network-heat-input.v1';
    readonly heaterId: string; readonly nodeId: string; readonly startAt: string;
    readonly stepSeconds: number; readonly energyJ: readonly number[] }
}

export interface BuildingThermalCheckpoint {
  readonly schema: 'panai.building-thermal-checkpoint.v1'
  readonly modelSha256: string
  readonly solverSha256: string
  readonly stateSha256: string
}

export interface WorldAssetRelationship {
  readonly id: string
  readonly kind: string
  readonly sourceAssetId: string
  readonly targetAssetId: string
  readonly sourcePort?: string
  readonly targetPort?: string
}

export interface WorldModelBinding {
  readonly id: string
  readonly kind: string
  readonly assetId: string
  readonly modelId: string
  readonly entityId: string
  readonly sourceSha256: string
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

export type ResultTransfer = HarvestResultTransfer | TankResumeResultTransfer | WaterIrrigationResultTransfer | FmiNetworkResumeTransfer |
  CosmosWorldStateTransfer | ImMeshToGazeboTransfer | GazeboMeshToGaussianTransfer |
  CrossSolverResumeTransfer | CoupledWorldResumeTransfer |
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
  HydraulicGridSupplyTransfer | ChlorideIrrigationTransfer | SoilRechargeTransfer | TideBerthTransfer | CoastalWaveTideTransfer | CoastalWaveBerthTransfer | CoastalSpectrumVoyageTransfer |
  ShoreStationTransfer | ShoreGridSupplyTransfer | QuayCraneStationTransfer | QuayCraneGridTransfer | CraneCargoYardTransfer |
  RailLoadingTransfer | RailFreightDeliveryTransfer | RailGridSupplyTransfer | RailFleetGridSupplyTransfer | CrowdRailDwellTransfer

export interface FmiNetworkResumeTransfer {
  readonly node: string
  readonly port: 'networkCheckpoint'
  readonly adapter: 'fmi-network-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface CosmosWorldStateTransfer {
  readonly node: string
  readonly port: 'finalWorldState'
  readonly adapter: 'world-state-to-cosmos3'
  readonly parameters: Readonly<Record<string, never>>
}

export interface ImMeshToGazeboTransfer {
  readonly node: string
  readonly port: 'mesh'
  readonly adapter: 'immesh-to-gazebo'
  readonly parameters: Readonly<Record<string, never>>
}

export interface GazeboMeshToGaussianTransfer {
  readonly node: string
  readonly port: 'collisionMesh'
  readonly adapter: 'gazebo-mesh-to-gaussian'
  readonly parameters: Readonly<Record<string, never>>
}

export interface Cosmos3GenerationInput {
  readonly schemaVersion: 1
  readonly prompt: string
  readonly seed?: number
  readonly numFrames?: 1 | 5 | 9 | 13 | 17
}

export interface CrossSolverResumeTransfer {
  readonly node: string
  readonly port: 'checkpoint'
  readonly adapter: 'cross-solver-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface CoupledWorldResumeTransfer {
  readonly node: string
  readonly port: 'checkpoint'
  readonly adapter: 'coupled-world-resume'
  readonly parameters: Readonly<Record<string, never>>
}

export interface CoupledTankForcing {
  readonly steps: number
  readonly inflowM3PerHour: number
  readonly demandM3PerHour: number
  readonly valveOpenFraction?: number
}

export interface CoupledWorldDeclaration {
  readonly schemaVersion: 1
  readonly stepSeconds: number
  readonly steps: number
  readonly execution?: 'process-isolated'
  readonly resumeFrom?: { readonly jobId: string; readonly nodeId: string; readonly sha256?: string }
  readonly eventPolicy?: {
    readonly mode: 'localize'
    readonly toleranceSeconds: number
    readonly maxIterations: number
  }
  readonly participants: Readonly<Record<string, {
    readonly assetId: string
    readonly model: Readonly<Record<string, unknown>>
  } & (
    | { readonly kind: 'tank' | 'electric-tank' | 'controlled-electric-tank'; readonly forcing: readonly CoupledTankForcing[] }
    | { readonly kind: 'fmi-controller' | 'battery'; readonly forcing?: never }
  )>>
  readonly connections: readonly {
    readonly from: readonly [participant: string, port: string]
    readonly to: readonly [participant: string, port: string]
  }[]
  readonly balances: readonly {
    readonly id: string; readonly participant: string; readonly quantity: string; readonly unit: string
    readonly absoluteTolerance: number; readonly relativeTolerance: number
  }[]
  readonly interfaceBalances?: readonly {
    readonly id: string; readonly source: string; readonly target: string
    readonly quantity: 'electrical-energy'; readonly unit: 'Wh'
    readonly absoluteTolerance: number; readonly relativeTolerance: number
  }[]
}

export interface BranchRunRequest {
  readonly source: { readonly jobId: string; readonly nodeId: string }
  readonly worldRevision: string
  readonly steps: number
  readonly baseline: string
  readonly branches: readonly {
    readonly id: string
    readonly forcing: Readonly<Record<string, readonly CoupledTankForcing[]>>
  }[]
}

export interface BranchRunPlan {
  readonly baseline: string
  readonly source: { readonly jobId: string; readonly nodeId: string; readonly elapsedSeconds: number;
    readonly sha256: string; readonly modelSha256: string; readonly inputSha256: string;
    readonly kind: 'completed' | 'recovery'; readonly inputKind: 'archived-solver-input' | 'workflow-template' }
  readonly startSeconds: number
  readonly stopSeconds: number
  readonly changedForcingParticipants: Readonly<Record<string, readonly string[]>>
}

interface CoupledWaterAccount {
  readonly deliveredM3: number
  readonly unmetM3: number
  readonly pumpConsumedWh: number
  readonly naturalInM3?: number
  readonly minimumLevelM?: number
}

interface CoupledElectricalAmounts {
  readonly batterySuppliedWh: number
  readonly pumpConsumedWh: number
  readonly busLossWh: number
  readonly unservedWh: number
}

interface CoupledAccounts {
  readonly schema: 'panai.coupled-world-accounts.v1'
  readonly modelSha256: string
  readonly startSeconds: number
  readonly stopSeconds: number
  readonly water: Readonly<Record<string, CoupledWaterAccount>>
  readonly electrical: Readonly<Record<string, CoupledElectricalAmounts & {
    readonly waterDeliveredM3: number
    readonly maximumWindowMeanSuppliedW?: number
    readonly undervoltageEvents: readonly { readonly type: 'undervoltage'; readonly effectiveSeconds: number;
      readonly trialSeconds: number; readonly bracketStartSeconds?: number; readonly bracketEndSeconds?: number }[]
  }>>
}

export interface BranchComparison {
  readonly jobId: string
  readonly worldRevision: string
  readonly state: JobState
  readonly plan: BranchRunPlan
  readonly branches: readonly {
    readonly id: string
    readonly state: JobState
    readonly changedForcingParticipants: readonly string[]
    readonly accounts?: CoupledAccounts
    readonly source?: AssetStateSource
    readonly inputSource?: AssetStateSource
    readonly delta?: {
      readonly water: Readonly<Record<string, CoupledWaterAccount>>
      readonly electrical: Readonly<Record<string, CoupledElectricalAmounts & { readonly firstUndervoltageSeconds: number | null }>>
    }
  }[]
}

export type BranchSearchMetric = 'water-delivered' | 'water-unmet' | 'water-inflow' |
  'tank-minimum-level' | 'pump-energy' | 'battery-energy' | 'unserved-electricity' | 'maximum-window-power'

interface BranchSearchQuantity {
  readonly metric: BranchSearchMetric
  readonly target: string
  readonly unit: 'm3' | 'm' | 'Wh' | 'W'
}

export type BranchSearchConstraint = BranchSearchQuantity & {
  readonly id: string
  readonly operator: '<=' | '>='
  readonly value: number
}

export interface BranchSearchVariable {
  readonly id: string
  readonly participant: string
  readonly periodIndex: number
  readonly field: 'inflowM3PerHour' | 'valveOpenFraction'
  readonly unit: 'm3/h' | '1'
  readonly values: readonly number[] | { readonly minimum: number; readonly maximum: number; readonly step: number }
}

export interface BranchSearchRequest extends Pick<BranchRunRequest, 'source' | 'worldRevision' | 'steps'> {
  readonly forcing: Readonly<Record<string, readonly CoupledTankForcing[]>>
  readonly variables: readonly BranchSearchVariable[]
  readonly constraints: readonly BranchSearchConstraint[]
  readonly objective: BranchSearchQuantity & { readonly direction: 'minimize' | 'maximize' }
}

export interface BranchSearchPlan extends Pick<BranchSearchRequest, 'variables' | 'constraints' | 'objective'> {
  readonly candidateCount: number
  readonly assignments: Readonly<Record<string, Readonly<Record<string, number>>>>
}

export interface BranchSearchResult extends Pick<BranchComparison, 'jobId' | 'worldRevision' | 'state'> {
  readonly status: 'running' | 'solved' | 'infeasible' | 'incomplete'
  readonly winnerId: string | null
  readonly source: BranchRunPlan['source']
  readonly startSeconds: number
  readonly stopSeconds: number
  readonly plan: BranchSearchPlan
  readonly candidates: readonly (BranchComparison['branches'][number] & {
    readonly values: Readonly<Record<string, number>>
    readonly objectiveValue?: number
    readonly constraints?: readonly (BranchSearchConstraint & { readonly actual: number; readonly margin: number; readonly passed: boolean })[]
    readonly feasible?: boolean
    readonly rank?: number
    readonly evaluationError?: string
  })[]
}

export type ForecastParameterTransfer =
  | { readonly variable: string; readonly mode: 'state-only' }
  | { readonly variable: string; readonly mode: 'add-to-inflow' | 'replace-valve-opening';
      readonly periodIndices: readonly number[] }

export interface RobustForecastRequest {
  readonly projectId: string
  readonly calibrationId: string
  readonly fitTolerance: { readonly unit: string; readonly maximumAbsoluteResidual: number }
  readonly steps: number
  readonly forcing: Readonly<Record<string, readonly CoupledTankForcing[]>>
  readonly transfer: readonly ForecastParameterTransfer[]
  readonly metrics: readonly (BranchSearchQuantity & { readonly id: string })[]
  readonly constraints: readonly BranchSearchConstraint[]
}

interface ForecastCheckpoint {
  readonly jobId: string
  readonly nodeId: string
  readonly sha256: string
  readonly inputSha256: string
  readonly elapsedSeconds: number
}

export interface RobustForecastPlan extends Pick<RobustForecastRequest, 'calibrationId' | 'fitTolerance' | 'metrics' | 'constraints'> {
  readonly searchJobId: string
  readonly modelSha256: string
  readonly bestFitId: string
  readonly startSeconds: number
  readonly stopSeconds: number
  readonly commonForcing: RobustForecastRequest['forcing']
  readonly transfer: readonly ForecastParameterTransfer[]
  readonly ensemble: readonly {
    readonly id: string
    readonly values: Readonly<Record<string, number>>
    readonly included: boolean
    readonly maximumAbsoluteResidual?: number
    readonly reason?: 'native-constraints' | 'fit-tolerance'
    readonly checkpoint?: ForecastCheckpoint
    readonly effectiveForcing?: RobustForecastRequest['forcing']
  }[]
}

type ForecastCheck = BranchSearchConstraint & { readonly actual: number; readonly margin: number; readonly passed: boolean }

export interface RobustForecastResult extends Pick<BranchComparison, 'jobId' | 'worldRevision' | 'state'> {
  readonly status: 'running' | 'complete' | 'incomplete'
  readonly robustFeasible: boolean | null
  readonly evaluatedCount: number
  readonly candidateCount: number
  readonly plan: RobustForecastPlan
  readonly candidates: readonly {
    readonly id: string
    readonly nodeId: string
    readonly state: JobState
    readonly values: Readonly<Record<string, number>>
    readonly checkpoint: ForecastCheckpoint
    readonly accounts?: CoupledAccounts
    readonly source?: AssetStateSource
    readonly inputSource?: AssetStateSource
    readonly metrics?: Readonly<Record<string, number>>
    readonly constraints?: readonly ForecastCheck[]
    readonly feasible?: boolean
    readonly evaluationError?: string
  }[]
  readonly envelopes: readonly (BranchSearchQuantity & { readonly id: string;
    readonly minimum: number; readonly maximum: number; readonly minimumCandidate: string; readonly maximumCandidate: string })[]
  readonly worstConstraints: readonly (ForecastCheck & { readonly worstCandidate: string; readonly allSatisfied: boolean | null })[]
}

export interface RobustSearchRequest extends RobustForecastRequest {
  readonly actionVariables: readonly BranchSearchVariable[]
  readonly objective: BranchSearchRequest['objective']
}

interface NativeDecisionQuantity {
  readonly metric: string
  readonly target: string
  readonly unit: string
}

export interface NativeDecisionRequest {
  readonly solver: SolverId
  readonly projectId: string
  readonly worldRevision: string
  readonly sources: readonly { readonly jobId: string; readonly nodeId: string }[]
  readonly actionVariables: readonly {
    readonly id: string; readonly variable: string; readonly unit: string; readonly periodIndex?: number
    readonly values: BranchSearchVariable['values']
  }[]
  readonly metrics: readonly (NativeDecisionQuantity & { readonly id: string })[]
  readonly constraints: readonly (NativeDecisionQuantity & {
    readonly id: string; readonly operator: '<=' | '>='; readonly value: number
  })[]
  readonly objective: NativeDecisionQuantity & { readonly direction: 'minimize' | 'maximize' }
}

interface NativeDecisionSource {
  readonly id: string
  readonly jobId: string
  readonly nodeId: string
  readonly inputSha256: string
  readonly metricsSha256: string
}

export interface NativeDecisionPlan extends Pick<NativeDecisionRequest, 'solver' | 'metrics' | 'constraints' | 'objective' | 'actionVariables'> {
  readonly clock: { readonly startAt: string; readonly horizonSeconds: number }
  readonly modelSha256: string | null
  readonly sources: readonly NativeDecisionSource[]
  readonly caseCount: number
  readonly actions: readonly {
    readonly id: string; readonly values: Readonly<Record<string, number>>
    readonly cases: readonly { readonly nodeId: string; readonly memberId: string }[]
  }[]
}

type NativeDecisionCheck = NativeDecisionRequest['constraints'][number] & {
  readonly actual: number; readonly margin: number; readonly passed: boolean
}

export interface NativeDecisionResult extends Pick<RobustSearchResult,
  'jobId' | 'worldRevision' | 'state' | 'status' | 'winnerId' | 'caseCount' | 'evaluatedCount'> {
  readonly plan: NativeDecisionPlan
  readonly actions: readonly (Pick<RobustSearchResult['actions'][number],
    'id' | 'values' | 'rank' | 'status' | 'robustFeasible' | 'evaluatedCount' | 'candidateCount' | 'worstObjective' | 'evaluationError'> & {
    readonly envelopes: readonly (NativeDecisionRequest['metrics'][number] & {
      readonly minimum: number; readonly maximum: number; readonly minimumCandidate: string; readonly maximumCandidate: string
    })[]
    readonly worstConstraints: readonly (NativeDecisionCheck & { readonly worstCandidate: string; readonly allSatisfied: boolean | null })[]
    readonly candidates: readonly {
      readonly id: string; readonly nodeId: string; readonly state: JobState; readonly scenario: NativeDecisionSource
      readonly accounts?: { readonly schema: 'panai.decision-metrics.v1'; readonly startAt: string; readonly horizonSeconds: number;
        readonly targets: Readonly<Record<string, Readonly<Record<string, number>>>> }
      readonly source?: AssetStateSource; readonly inputSource?: AssetStateSource
      readonly metrics?: Readonly<Record<string, number>>; readonly constraints?: readonly NativeDecisionCheck[]
      readonly objectiveValue?: number; readonly feasible?: boolean; readonly evaluationError?: string
    }[]
  })[]
}

export interface RobustSearchPlan extends RobustForecastPlan {
  readonly objective: BranchSearchRequest['objective']
  readonly actionVariables: readonly BranchSearchVariable[]
  readonly caseCount: number
  readonly actions: readonly {
    readonly id: string
    readonly values: Readonly<Record<string, number>>
    readonly commonForcing: RobustForecastRequest['forcing']
    readonly cases: readonly {
      readonly nodeId: string
      readonly memberId: string
      readonly effectiveForcing: RobustForecastRequest['forcing']
    }[]
  }[]
}

export interface RobustSearchResult extends Pick<BranchComparison, 'jobId' | 'worldRevision' | 'state'> {
  readonly status: 'running' | 'solved' | 'infeasible' | 'incomplete'
  readonly winnerId: string | null
  readonly caseCount: number
  readonly evaluatedCount: number
  readonly plan: RobustSearchPlan
  readonly actions: readonly (Pick<RobustForecastResult,
    'status' | 'robustFeasible' | 'evaluatedCount' | 'candidateCount' | 'envelopes' | 'worstConstraints'> & {
    readonly id: string
    readonly values: Readonly<Record<string, number>>
    readonly rank?: number
    readonly evaluationError?: string
    readonly worstObjective: { readonly value: number; readonly candidateId: string; readonly nodeId: string; readonly unit: string } | null
    readonly candidates: readonly (RobustForecastResult['candidates'][number] & { readonly objectiveValue?: number })[]
  })[]
}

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
  | { readonly node: string; readonly port: 'heat'; readonly adapter: 'auxiliary-heat-to-network';
      readonly parameters: { readonly heaterId: string; readonly nodeId: string } }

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

interface AssetStateIdentity {
  readonly worldRevision: string
  readonly jobId: string
  readonly assetId: string
  readonly quantity: string
  readonly spaceGlobalId?: string
  readonly designDay?: string
  readonly timeBasis?: string
  readonly referenceFrame?: string
  readonly valueShape?: 'vector3'
  readonly positionM?: AssetStateVector
}

export type AssetStateVector = readonly [number, number, number]

interface AssetStateWindow {
  readonly startTimeSeconds: number
  readonly endTimeSeconds: number
}

type AssetStateInterval = AssetStateWindow & (
  | { readonly endingHourLocal: number }
  | { readonly startLocalStandardTime: string; readonly endLocalStandardTime: string; readonly utcOffsetMinutes: number }
)

type AssetStateFailure =
  | { readonly status: 'missing' | 'out-of-range'; readonly unit: string; readonly source: AssetStateSource;
      readonly coverage?: AssetStateWindow }
  | { readonly status: 'ambiguous'; readonly nodeIds: readonly string[] }
  | { readonly status: 'unavailable'; readonly nodeId?: string; readonly nodeState?: JobState }

export type AssetStateSample = AssetStateIdentity & { readonly requestedTimeSeconds: number } & (
  | AssetStateFailure
  | { readonly status: 'sampled'; readonly value: number | AssetStateVector; readonly sampleTimeSeconds: number;
      readonly unit: string; readonly source: AssetStateSource }
  | { readonly status: 'event'; readonly value: boolean; readonly eventTimeSeconds: number;
      readonly unit: string; readonly source: AssetStateSource }
  | { readonly status: 'interval'; readonly value: number; readonly statistic: 'sum';
      readonly unit: 'J'; readonly source: AssetStateSource; readonly spaceGlobalId: string; readonly interval: AssetStateInterval }
)

export type AssetStateSeries = AssetStateIdentity & { readonly requestedWindow: AssetStateWindow } & (
  | AssetStateFailure
  | {
      readonly status: 'series'
      readonly unit: string
      readonly source: AssetStateSource
      readonly coverage: AssetStateWindow
      readonly nextStartTimeSeconds: number | null
    } & (
      | { readonly timeKind: 'point'; readonly samples: readonly {
          readonly value: number | AssetStateVector; readonly sampleTimeSeconds: number
        }[] }
      | { readonly timeKind: 'event'; readonly samples: readonly { readonly value: boolean; readonly eventTimeSeconds: number }[] }
      | { readonly timeKind: 'interval'; readonly statistic: 'sum'; readonly samples: readonly {
          readonly value: number; readonly interval: AssetStateInterval
        }[] }
    )
)

export interface AssetStateCatalog {
  readonly jobId: string
  readonly worldRevision: string
  readonly entries: readonly {
    readonly nodeId: string
    readonly nodeState: JobState
    readonly solver: SolverId
    readonly assetId: string
    readonly assetKind: string
    readonly timeKind: 'point' | 'interval' | 'event' | 'static'
    readonly timeBasis: string
    readonly referenceFrame: string
    readonly valueShape?: 'scalar' | 'vector3'
    readonly availability: 'available' | 'node-unavailable' | 'artifact-unavailable'
    readonly source?: AssetStateSource
    readonly quantities: readonly { readonly quantity: string; readonly unit: string }[]
    readonly series: readonly {
      readonly spaceGlobalId?: string
      readonly designDay?: string
      readonly coverage: AssetStateWindow
      readonly sampleCounts: Readonly<Record<string, number>>
    }[]
  }[]
}

interface AssetStateSource {
  readonly fromNode: string
  readonly sha256: string
  readonly path: string
  readonly fieldSourceSha256?: Readonly<Record<string, string>>
}

export interface WorldAdvanceSource {
  readonly jobId: string
  readonly nodeId: string
  readonly sha256?: string
}

export interface WorldAdvanceRequest {
  readonly source: WorldAdvanceSource
  readonly worldRevision: string
  readonly steps: number
  readonly observation?: {
    readonly modelId: string
    readonly sourceFile: string
    readonly sourceSha256: string
    readonly gaussianToWorld: {
      readonly positionM: AssetStateVector
      readonly orientationXyzw: readonly [number, number, number, number]
    }
    readonly camera: {
      readonly width: number; readonly height: number
      readonly eyeM: AssetStateVector; readonly targetM: AssetStateVector; readonly up: AssetStateVector
      readonly fovYDeg: number; readonly nearM: number; readonly farM: number
      readonly mountBodyId?: string
    }
  }
  readonly actions:
    | { readonly kind: 'forcing'; readonly forcing: Readonly<Record<string, readonly CoupledTankForcing[]>> }
    | { readonly kind: 'rigid-velocity'; readonly commands: readonly {
        readonly step: number; readonly body: string; readonly setVelocityMps: AssetStateVector
      }[] }
    | { readonly kind: 'depth-stop'; readonly observationNodeId: string; readonly body: string
        readonly cruiseSpeedMps: number; readonly stopDistanceM: number }
}

export interface WorldAdvancePlan {
  readonly source: WorldAdvanceSource
  readonly mode: 'verified-native-replay' | 'joint-checkpoint'
  readonly solver: SolverId
  readonly nodeId: string
  readonly steps: number
  readonly stepSeconds: number
  readonly startSeconds: number
  readonly stopSeconds: number
  readonly startStep?: number
  readonly stopStep?: number
  readonly modelSha256?: string
  readonly collisionMeshSha256?: string
  readonly collisionReceiptSha256?: string
  readonly observationNodeId?: string
  readonly depthDecision?: {
    readonly body: string
    readonly reason: 'clear' | 'obstacle' | 'no-valid-depth'
    readonly clearanceM: number | null
    readonly validSamples: number
    readonly stopDistanceM: number
    readonly simulationTimeSeconds: number
    readonly setVelocityMps: AssetStateVector
    readonly observationSource: AssetStateSource
    readonly depthSource: AssetStateSource
  }
  readonly runtimeVersion?: string
  readonly device?: string
}

export interface WorldAdvanceResult {
  readonly jobId: string
  readonly worldRevision: string
  readonly state: JobState
  readonly plan: WorldAdvancePlan
  readonly nextSource?: WorldAdvanceSource
  readonly stateSource?: AssetStateSource
  readonly nativeReceipt?: string
  readonly observation?: { readonly state: JobState; readonly nativeReceipt?: string }
  readonly finalBodies?: Readonly<Record<string, {
    readonly positionM: AssetStateVector
    readonly orientationXyzw: readonly [number, number, number, number]
    readonly linearVelocityMps: AssetStateVector
    readonly angularVelocityRadS: AssetStateVector
  }>>
  readonly finalTankLevelsM?: Readonly<Record<string, number>>
  readonly balances?: Readonly<Record<string, number>>
  readonly events?: { readonly source: AssetStateSource; readonly items: readonly Readonly<Record<string, unknown>>[] }
}

export interface WorldSessionOpenRequest {
  readonly projectId: string
  readonly worldRevision: string
  readonly collision: {
    readonly schemaVersion: 1
    readonly assetId: string
    readonly modelId: string
    readonly frameId: string
    readonly meshFrameId: string
    readonly sourceFile: string
    readonly sourceSha256: string
    readonly meshToWorld: NonNullable<WorldAdvanceRequest['observation']>['gaussianToWorld']
    readonly scene?: {
      readonly schemaVersion: 1
      readonly dtSeconds: number
      readonly gravityMps2?: number
      readonly ground?: boolean
      readonly bodies: readonly {
        readonly id: string; readonly shape: 'box'; readonly sizeM: AssetStateVector
        readonly positionM: AssetStateVector; readonly densityKgM3?: number
      }[]
    }
  }
  readonly usdScene?: {
    readonly modelId: string; readonly sourceFile: string; readonly sourceSha256: string
    readonly dtSeconds: number; readonly ground?: boolean
  }
  readonly imuBodyId?: string
  readonly imuEverySteps?: number
  readonly camera?: { readonly everySteps: number; readonly observation: NonNullable<WorldAdvanceRequest['observation']> }
}

export interface WorldSessionState {
  readonly step: number
  readonly timeSeconds: number
  readonly bodies: NonNullable<WorldAdvanceResult['finalBodies']>
  readonly joints?: Readonly<Record<string, { readonly positionRad: number; readonly velocityRadS: number }>>
}

export interface WorldSession {
  readonly schema: 'panai.world-session.v1'
  readonly id: string
  readonly projectId: string
  readonly worldRevision: string
  readonly solver: 'gazebo-mesh'
  readonly status: 'active' | 'interrupted' | 'closed'
  readonly recoveryMode: 'verified-replay'
  readonly state: WorldSessionState
  readonly stepSeconds: number
  readonly maxSteps: number
  readonly runtimeVersion: string
  readonly usdSource?: { readonly artifact: string; readonly sha256: string; readonly sourceSha256: string }
  readonly joints?: readonly ({ readonly path: string; readonly parent: string | null; readonly child: string
    readonly anchorM: AssetStateVector } & (
    | { readonly type: 'fixed' }
    | { readonly type: 'revolute'; readonly axis: AssetStateVector; readonly lowerRad: number; readonly upperRad: number
        readonly drive?: { readonly stiffnessNmPerRad: number; readonly dampingNmSecondsPerRad: number
          readonly maxTorqueNm: number; readonly targetPositionRad: number; readonly targetVelocityRadS: number } }
  ))[]
  readonly frameCount: number
  readonly frames: readonly { readonly step: number; readonly artifact: string; readonly sha256: string }[]
}

export interface WorldSessionStepRequest {
  readonly expectedStep: number
  readonly steps: number
  readonly actions: Extract<WorldAdvanceRequest['actions'], { kind: 'rigid-velocity' }>['commands']
  readonly jointActions?: readonly { readonly step: number; readonly jointPath: string; readonly velocityRadS: number }[]
}

export interface WorldSessionFrame {
  readonly sessionId: string
  readonly worldRevision: string
  readonly startStep: number
  readonly state: WorldSessionState
  readonly artifact: string
  readonly imu: readonly {
    readonly stampNs: number; readonly assetId: string
    readonly orientationXyzw: readonly [number, number, number, number]
    readonly specificForceMps2: AssetStateVector; readonly angularVelocityRadS: AssetStateVector
  }[]
  readonly cameras: readonly ({ readonly step: number; readonly timeSeconds: number } & (
    | { readonly status: 'captured'; readonly artifact: string; readonly rgbSha256: string; readonly depthSha256: string }
    | { readonly status: 'failed'; readonly error: string }
  ))[]
}

export interface DepthRunRequest {
  readonly source: WorldAdvanceSource
  readonly worldRevision: string
  readonly stepsPerCycle: number
  readonly maxCycles: number
  readonly actions: Extract<WorldAdvanceRequest['actions'], { readonly kind: 'depth-stop' }>
}

export interface DepthRunProgress {
  readonly request: DepthRunRequest
  readonly nextSource: WorldAdvanceSource
  readonly activeJobId?: string
  readonly stopReason?: 'obstacle' | 'no-valid-depth' | 'cycle-limit'
  readonly observation?: WorldAdvanceResult['observation']
  readonly cycles: readonly {
    readonly jobId: string
    readonly state: JobState
    readonly stopSeconds: number
    readonly decision: NonNullable<WorldAdvancePlan['depthDecision']>
  }[]
}

export type AssetFieldSample = AssetStateIdentity & (
  | Extract<AssetStateFailure, { status: 'unavailable' | 'ambiguous' }>
  | { readonly status: 'field'; readonly sampleStatus: string; readonly value: number | AssetStateVector | null;
      readonly positionM: AssetStateVector; readonly referenceFrame: string;
      readonly unit: string; readonly source: AssetStateSource }
)

interface AssetStateQuery {
  readonly worldRevision: string
  readonly quantity: string
  readonly nodeId?: string
  readonly spaceGlobalId?: string
  readonly designDay?: string
  readonly signal?: AbortSignal
}

export interface AssetStateComparisonQuery {
  readonly worldRevision: string
  readonly assetId: string
  readonly quantity: string
  readonly timeSeconds: number
  readonly spaceGlobalId?: string
  readonly designDay?: string
  readonly baseline: { readonly jobId: string; readonly nodeId?: string }
  readonly candidate: { readonly jobId: string; readonly nodeId?: string }
  readonly limits?: { readonly minimum?: number; readonly maximum?: number }
}

type AssetStateComparedValue = Extract<AssetStateSample, { status: 'sampled' | 'interval' }> & {
  readonly value: number
  readonly inputSource: AssetStateSource
  readonly solver: SolverId
  readonly solverVersion: string
  readonly modelSha256?: string
}

export type AssetStateComparison = Pick<AssetStateComparisonQuery, 'worldRevision' | 'assetId' | 'quantity' | 'timeSeconds'> & (
  | { readonly status: 'incomparable'; readonly reason: string;
      readonly baseline: AssetStateSample; readonly candidate: AssetStateSample }
  | { readonly status: 'compared'; readonly delta: number; readonly unit: string; readonly sameInput: boolean;
      readonly sameModel?: boolean;
      readonly changedInputFields: readonly string[];
      readonly baseline: AssetStateComparedValue; readonly candidate: AssetStateComparedValue;
      readonly limits?: { readonly minimum?: number; readonly maximum?: number;
        readonly baselineMeets: boolean; readonly candidateMeets: boolean } }
)

function assetStateParams(query: AssetStateQuery): URLSearchParams {
  const params = new URLSearchParams({ worldRevision: query.worldRevision, quantity: query.quantity })
  for (const key of ['nodeId', 'spaceGlobalId', 'designDay'] as const) {
    const value = query[key]
    if (value !== undefined) params.set(key, value)
  }
  return params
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
  readonly branchPlan?: BranchRunPlan
  readonly searchPlan?: BranchSearchPlan
  readonly robustPlan?: RobustForecastPlan | RobustSearchPlan
  readonly decisionPlan?: NativeDecisionPlan
  readonly worldAdvance?: WorldAdvancePlan
  readonly depthRun?: DepthRunProgress
  readonly nodes: readonly (WorkflowNode & {
    readonly state: JobState
    readonly exitCode: number | null
    readonly resultArtifact?: string
    readonly recoveryArtifact?: string
    readonly recovery?: { readonly elapsedSeconds: number; readonly sha256: string }
    readonly resumedFromRecovery?: { readonly jobId: string; readonly nodeId: string;
      readonly elapsedSeconds: number; readonly sha256: string }
    readonly resumedFromCheckpoint?: { readonly jobId: string; readonly nodeId: string;
      readonly elapsedSeconds: number; readonly sha256: string; readonly kind: 'completed' }
    readonly samplesArtifact?: string
    readonly seriesArtifact?: string
    readonly fieldProbeEvidence?: { readonly source: string
      readonly sourceSha256: Readonly<Record<string, string>>
      readonly outputSha256: Readonly<Record<string, string>>
      readonly points: readonly { readonly assetId: string; readonly positionM: readonly [number, number, number] }[]
    }
    readonly inputArtifact?: { readonly fromNode: string; readonly path: string; readonly sha256: string }
    readonly asset?: { readonly id: string; readonly kind: string;
      readonly observations: readonly (WorldObservation & { readonly parameter: string })[];
      readonly modelBindings?: readonly WorldModelBinding[] }
    readonly worldAssets?: Readonly<Record<string, { readonly id: string; readonly kind: string }>>
    readonly resultBinding?: ResultBindingReceipt
    readonly resultBindings?: readonly (ResultBindingReceipt & { readonly inputField: string })[]
  })[]
}

export interface PhysicalPortContract {
  readonly quantity: string
  readonly unit: string
  readonly timeKind: string
  readonly timeBasis: string
  readonly referenceFrame: string
}

export interface PlatformCapabilities {
  readonly version: string
  readonly commands: readonly string[]
  readonly transports: readonly ('rest' | 'websocket')[]
  readonly worldAdvanceModes?: Readonly<Partial<Record<SolverId, WorldAdvancePlan['mode']>>>
  readonly branchSearchMetrics?: Readonly<Record<BranchSearchMetric, {
    readonly targetKind: 'asset' | 'interface'
    readonly unit: string
    readonly timeKind: string
  }>>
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
    resultPorts?: Readonly<Record<string, { readonly schema: string; readonly file: string; readonly physical?: PhysicalPortContract }>>
    physicalInputs?: Readonly<Record<string, PhysicalPortContract & { readonly matchInputFields?: readonly string[] }>>
    stateOutput?: { readonly file: string; readonly maxBytes: number; readonly timeKind: 'point' | 'interval';
      readonly timeBasis: string; readonly referenceFrame: string; readonly statistic?: 'sum';
      readonly assetRole?: string; readonly assetColumn?: string; readonly assetParticipantKinds?: readonly string[];
      readonly columns: Readonly<Record<string, readonly [column: string, unit: string]>> } | null
    couplingAdapters?: Readonly<Record<string, {
      readonly inputs: Readonly<Record<string, Omit<PhysicalPortContract, 'timeBasis'> & { readonly shape: string }>>
      readonly outputs: Readonly<Record<string, Omit<PhysicalPortContract, 'timeBasis'> & { readonly shape: string }>>
      readonly assetKinds: readonly string[]
      readonly balances: Readonly<Record<string, string>>
    }>>
    eventOutput?: { readonly file: string; readonly maxBytes: number; readonly timeKind: 'event';
      readonly timeBasis: string; readonly referenceFrame: string;
      readonly columns: Readonly<Record<string, readonly [column: string, unit: string]>> } | null
    decision?: {
      readonly receipt: { readonly file: string; readonly schema: string }
      readonly modelDigestMetric?: string
      readonly modelDigestInput?: string
      readonly variables: Readonly<Record<string, { readonly path: readonly string[]; readonly durationField?: string;
        readonly unit: string; readonly minimum: number; readonly maximum: number; readonly timeKind: string }>>
      readonly metrics: Readonly<Record<string, { readonly unit: string; readonly timeKind: string }>>
    } | null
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
  assetStateCatalog(jobId: string, worldRevision: string, options: { signal?: AbortSignal } = {}): Promise<AssetStateCatalog> {
    const params = new URLSearchParams({ worldRevision })
    return this.request(`/jobs/${encodeURIComponent(jobId)}/state-catalog?${params}`, { signal: options.signal })
  }
  assetState(jobId: string, assetId: string, query: AssetStateQuery & { timeSeconds: number }): Promise<AssetStateSample> {
    const params = assetStateParams(query)
    params.set('timeSeconds', String(query.timeSeconds))
    return this.request(`/jobs/${encodeURIComponent(jobId)}/assets/${encodeURIComponent(assetId)}/state?${params}`,
      { signal: query.signal })
  }
  assetStateSeries(jobId: string, assetId: string, query: AssetStateQuery & AssetStateWindow & { limit?: number }): Promise<AssetStateSeries> {
    const params = assetStateParams(query)
    params.set('startTimeSeconds', String(query.startTimeSeconds))
    params.set('endTimeSeconds', String(query.endTimeSeconds))
    if (query.limit !== undefined) params.set('limit', String(query.limit))
    return this.request(`/jobs/${encodeURIComponent(jobId)}/assets/${encodeURIComponent(assetId)}/state/series?${params}`,
      { signal: query.signal })
  }
  assetField(jobId: string, assetId: string, query: Pick<AssetStateQuery, 'worldRevision' | 'quantity' | 'nodeId' | 'signal'>): Promise<AssetFieldSample> {
    const params = assetStateParams(query)
    return this.request(`/jobs/${encodeURIComponent(jobId)}/assets/${encodeURIComponent(assetId)}/state/field?${params}`,
      { signal: query.signal })
  }
  compareAssetState(query: AssetStateComparisonQuery, options: { signal?: AbortSignal } = {}): Promise<AssetStateComparison> {
    return this.request('/state-comparisons', {
      method: 'POST', body: JSON.stringify(query), signal: options.signal,
    })
  }
  /** Reuse the same key and scenario to recover the original job after a lost response. */
  submitScenario(scenario: WorldScenario, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/scenarios', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey },
      body: JSON.stringify(scenario),
    })
  }
  submitBranchRun(request: BranchRunRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/branch-runs', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  branchComparison(jobId: string, options: { signal?: AbortSignal } = {}): Promise<BranchComparison> {
    return this.request(`/jobs/${encodeURIComponent(jobId)}/branch-comparison`, { signal: options.signal })
  }
  submitBranchSearch(request: BranchSearchRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/branch-searches', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  branchSearchResults(jobId: string, options: { signal?: AbortSignal } = {}): Promise<BranchSearchResult> {
    return this.request(`/jobs/${encodeURIComponent(jobId)}/branch-search`, { signal: options.signal })
  }
  replayObservations(request: ObservationReplayRequest, options: { signal?: AbortSignal } = {}): Promise<ObservationReplayReceipt> {
    return this.request('/observation-replays', { method: 'POST', body: JSON.stringify(request), signal: options.signal })
  }
  calibrateObservations(request: ObservationCalibrationRequest, options: { signal?: AbortSignal } = {}): Promise<ObservationCalibrationReceipt> {
    return this.request('/calibrations', { method: 'POST', body: JSON.stringify(request), signal: options.signal })
  }
  observationAnalysis(projectId: string, receiptId: string, options: { signal?: AbortSignal } = {}): Promise<ObservationReplayReceipt | ObservationCalibrationReceipt> {
    return this.request(`/projects/${encodeURIComponent(projectId)}/analysis/${encodeURIComponent(receiptId)}`,
      { signal: options.signal })
  }
  submitRobustForecast(request: RobustForecastRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/robust-forecasts', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  robustForecastResults(jobId: string, options: { signal?: AbortSignal } = {}): Promise<RobustForecastResult> {
    return this.request(`/jobs/${encodeURIComponent(jobId)}/robust-forecast`, { signal: options.signal })
  }
  submitRobustSearch(request: RobustSearchRequest | NativeDecisionRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/robust-searches', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  robustSearchResults(jobId: string, options: { signal?: AbortSignal } = {}): Promise<RobustSearchResult> {
    return this.request(`/jobs/${encodeURIComponent(jobId)}/robust-search`, { signal: options.signal })
  }
  nativeDecisionResults(jobId: string, options: { signal?: AbortSignal } = {}): Promise<NativeDecisionResult> {
    return this.request(`/jobs/${encodeURIComponent(jobId)}/robust-search`, { signal: options.signal })
  }
  advanceWorld(request: WorldAdvanceRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/world-advances', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  worldAdvanceResult(jobId: string, options: { signal?: AbortSignal } = {}): Promise<WorldAdvanceResult> {
    return this.request(`/jobs/${encodeURIComponent(jobId)}/world-advance`, { signal: options.signal })
  }
  runDepth(request: DepthRunRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorkflowJob> {
    return this.request('/depth-runs', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  openWorldSession(request: WorldSessionOpenRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorldSession> {
    return this.request('/world-sessions', {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  worldSession(sessionId: string, options: { signal?: AbortSignal } = {}): Promise<WorldSession> {
    return this.request(`/world-sessions/${encodeURIComponent(sessionId)}`, { signal: options.signal })
  }
  stepWorldSession(sessionId: string, request: WorldSessionStepRequest, idempotencyKey: string, options: { signal?: AbortSignal } = {}): Promise<WorldSessionFrame> {
    return this.request(`/world-sessions/${encodeURIComponent(sessionId)}/steps`, {
      method: 'POST', signal: options.signal, headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(request),
    })
  }
  restoreWorldSession(sessionId: string, options: { signal?: AbortSignal } = {}): Promise<WorldSession> {
    return this.request(`/world-sessions/${encodeURIComponent(sessionId)}/restore`, { method: 'POST', signal: options.signal })
  }
  closeWorldSession(sessionId: string, options: { signal?: AbortSignal } = {}): Promise<WorldSession> {
    return this.request(`/world-sessions/${encodeURIComponent(sessionId)}/close`, { method: 'POST', signal: options.signal })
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
  validateWorkflow(projectId: string, nodes: readonly WorkflowNodeSpec[],
                   options: { signal?: AbortSignal; worldRevision?: string } = {}) {
    return this.request<{ valid: true; worldRevision: string | null; nodeCount: number }>('/workflows/validate', {
      method: 'POST', signal: options.signal, body: JSON.stringify({ projectId, nodes, worldRevision: options.worldRevision }),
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
