import { memo } from 'react'
import { fmtNum, fmtShortTime } from '../lib/format'
import { LEVEL_LABEL } from '../lib/risk'
import type { Route } from '../lib/types'

interface Props {
  route: Route
  onFocus: (index: number) => void
}

/** Every checkpoint of the selected route as a table, so nothing is map-only. */
function CheckpointLog({ route, onFocus }: Props) {
  const flagged = route.checkpoints.filter((c) => c.level !== 'low').length
  return (
    <details className="log">
      <summary>
        Checkpoint log · Route {route.id}
        <span>{route.checkpoints.length} stops · {flagged} above Low</span>
      </summary>
      <div className="log__scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Mile</th>
              <th scope="col">Arrive</th>
              <th scope="col">Wind</th>
              <th scope="col">Rain</th>
              <th scope="col">Snow</th>
              <th scope="col">Risk</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((c) => (
              <tr key={c.index}>
                <td>
                  <button type="button" className="linkbtn" onClick={() => onFocus(c.index)}
                    aria-label={`Show mile ${fmtNum(c.mile)} on the map`}>
                    {fmtNum(c.mile)}
                  </button>
                </td>
                <td>{fmtShortTime(new Date(c.eta))}</td>
                <td>{c.weather ? fmtNum(c.weather.wind_mph) : '–'}</td>
                <td>{c.weather ? fmtNum(c.weather.rain_in_hr, 2) : '–'}</td>
                <td>{c.weather ? fmtNum(c.weather.snow_in_hr, 2) : '–'}</td>
                <td><span className={`chip chip--${c.level}`}>{LEVEL_LABEL[c.level]}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="log__units">Wind mph (sustained) · rain and snow in/hr · times in your time zone</p>
    </details>
  )
}

export default memo(CheckpointLog)
