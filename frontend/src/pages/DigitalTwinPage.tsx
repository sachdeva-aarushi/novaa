import React from 'react'
import { PlantTwinCanvas } from '../components/plant-twin/PlantTwinCanvas'

export const DigitalTwinPage: React.FC = () => {
  return (
    <div className="h-screen w-full overflow-hidden relative bg-zinc-100">
      <PlantTwinCanvas minimal />
    </div>
  )
}

export default DigitalTwinPage
