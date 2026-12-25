import React, { Suspense, useMemo } from 'react'
import { Canvas } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei'
import { EquipmentItem } from '../plant-twin/types'
import { Furnace } from '../plant-twin/equipment/Furnace'
import { Coil } from '../plant-twin/equipment/Coil'
import { Tank } from '../plant-twin/equipment/Tank'
import { Compressor } from '../plant-twin/equipment/Compressor'
import { Column } from '../plant-twin/equipment/Column'
import { HeatExchanger } from '../plant-twin/equipment/HeatExchanger'
import { Pump } from '../plant-twin/equipment/Pump'
import { Valve } from '../plant-twin/equipment/Valve'
import { Burner } from '../plant-twin/equipment/Burner'
import { TransferLineExchanger } from '../plant-twin/equipment/TransferLineExchanger'
import { QuenchTower } from '../plant-twin/equipment/QuenchTower'
import { UtilityHeader } from '../plant-twin/equipment/UtilityHeader'
import { FlareStack } from '../plant-twin/equipment/FlareStack'
import { ESDValve } from '../plant-twin/equipment/ESDValve'
import { GasDetector } from '../plant-twin/equipment/GasDetector'
import { CanvasErrorBoundary } from '../common/CanvasErrorBoundary'

function resolveEquipmentComponent(type: EquipmentItem['type']): React.FC<any> {
  switch (type) {
    case 'furnace':
      return Furnace
    case 'burner':
      return Burner
    case 'transferLineExchanger':
      return TransferLineExchanger
    case 'quenchTower':
      return QuenchTower
    case 'utilityHeader':
      return UtilityHeader
    case 'flareStack':
      return FlareStack
    case 'esdValve':
      return ESDValve
    case 'gasDetector':
      return GasDetector
    case 'preheater':
    case 'heatExchanger':
      return HeatExchanger
    case 'column':
      return Column
    case 'compressor':
      return Compressor
    case 'pump':
      return Pump
    case 'valve':
      return Valve
    case 'coil':
      return Coil
    case 'knockoutDrum':
    case 'tank':
    default:
      return Tank
  }
}

interface EquipmentModelPreviewProps {
  equipment: EquipmentItem
}

/**
 * Compact preview rendering the existing unmodified plant-twin equipment model
 * strictly for the currently selected equipment item.
 */
export const EquipmentModelPreview: React.FC<EquipmentModelPreviewProps> = ({
  equipment,
}) => {
  const centeredItem = useMemo<EquipmentItem>(
    () => ({
      ...equipment,
      position: [0, 0, 0],
    }),
    [equipment]
  )

  const ModelComponent = resolveEquipmentComponent(equipment.type)

  return (
    <CanvasErrorBoundary label={`${equipment.tag} model preview unavailable`}>
      <div className="w-full h-[240px] rounded-[20px] overflow-hidden border border-zinc-900/[0.08] bg-zinc-100 relative">
        <Canvas
          key={equipment.id}
          camera={{ position: [14, 11, 16], fov: 38 }}
          dpr={[1, 1.5]}
          gl={{ antialias: true }}
        >
          <color attach="background" args={['#f4f4f5']} />
          <ambientLight intensity={0.85} />
          <directionalLight position={[12, 18, 10]} intensity={1.1} />
          <directionalLight position={[-10, 8, -8]} intensity={0.45} />
          <Suspense fallback={null}>
            <ModelComponent
              equipment={centeredItem}
              isSelected={true}
              onClick={() => undefined}
            />
          </Suspense>
          <OrbitControls
            enablePan={false}
            enableZoom={true}
            autoRotate={true}
            autoRotateSpeed={1.2}
            minDistance={6}
            maxDistance={40}
          />
        </Canvas>
        <div className="pointer-events-none absolute bottom-2.5 left-3 px-2.5 py-1 rounded-full bg-white/85 backdrop-blur-sm border border-zinc-900/10 text-[10px] font-mono text-zinc-700">
          {equipment.tag} · {equipment.type}
        </div>
      </div>
    </CanvasErrorBoundary>
  )
}

export default EquipmentModelPreview
