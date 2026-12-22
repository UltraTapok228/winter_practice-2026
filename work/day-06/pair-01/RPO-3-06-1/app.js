const map = L.map('map', {
  preferCanvas: true, minZoom: 16, maxZoom: 19,
  maxBounds: [[59.9328, 30.322], [59.9442, 30.3446]]
}).setView([59.9376, 30.334], 16)
map.attributionControl.addAttribution(
  '<a href="https://osm.org/copyright">© OpenStreetMap</a> · OpenFreeMap / OpenMapTiles')
const colors = {
  landcover: '#b2d49b', water: '#75bff4',
  building: '#d8d1c0', transportation: '#ffffff'
}
for (const [name, color] of Object.entries(colors)) {
  L.geoJSON(city[name], {
    interactive: false,
    style: {color, weight: name === 'transportation' ? 4 : 0.6,
            fillOpacity: 1}
  }).addTo(map)
}
const museum = [59.9388, 30.3303]
const theatre = [59.9345, 30.3377]
const kazan = [59.9343, 30.3245]
const places = [museum, theatre, kazan]
const orange = '#e64017'
function dot(pos, color, size = 8) {
  return L.circleMarker(pos, {
    color: 'white', weight: 2, radius: size,
    fillColor: color, fillOpacity: 1
  })
}
function stopAt(pos, text) {
  dot(pos, orange).addTo(map).bindTooltip(text, {
    permanent: true, direction: 'top', className: 'label',
    offset: [0, -8]
  })
}
stopAt(museum, 'А  /  Русский музей')
stopAt(theatre, 'Б  /  Александринский театр')
stopAt(kazan, 'В  /  Казанский собор')
function street(pos, name, angle) {
  const icon = L.divIcon({className: 'street', iconSize: [172, 16],
    html: '<div style="transform:rotate(' + angle + 'deg)">' + name + '</div>'})
  L.marker(pos, {icon, interactive: false}).addTo(map)
}
street([59.9359, 30.3328], 'НЕВСКИЙ ПРОСПЕКТ', 14)
street([59.9404, 30.3331], 'МИХАЙЛОВСКИЙ САД', 11)
const el = id => document.getElementById(id)
function panel(name, fields) {
  const box = document.createElement('section')
  box.innerHTML = '<h2>' + name + '</h2>' + fields
  el('tools').append(box)
}
panel('01 / Прогулка', `
  <select id="place" aria-label="Место">
    <option>Русский музей</option>
    <option>Александринский театр</option>
    <option>Казанский собор</option>
  </select><output id="walk">Выберите точку на карте</output>`)
const pin = dot(museum, '#2939b6')
function pick(pos) {
  pin.setLatLng(pos).addTo(map)
  const m = Math.round(pin.getLatLng().distanceTo(museum))
  el('walk').textContent = m + ' м от музея'
}
map.on('click', e => pick(e.latlng))
el('place').onchange = e => pick(places[e.target.selectedIndex])
function advice(m) {
  return m <= 500 ? 'пешком' : 'транспорт'
}
function showAdvice() {
  const m = Math.round(pin.getLatLng().distanceTo(museum))
  el('walk').textContent += ' · ' + advice(m)
}
map.on('click', showAdvice)
el('place').addEventListener('change', showAdvice)
const wiki = 'https://ru.wikipedia.org/w/api.php?action=query' +
  '&list=geosearch&gscoord=59.9345%7C30.3377&gsradius=700' +
  '&gslimit=15&format=json&origin=*'
const sights = L.layerGroup().addTo(map)
panel('У театра', '<button id="find">Википедия</button><output id="found"></output>')
el('find').onclick = async () => {
  if (sights.getLayers().length) {
    sights.clearLayers()
    el('found').textContent = ''
    return
  }
  el('find').disabled = true
  try {
    const data = await (await fetch(wiki)).json()
    if (data.error) throw Error(data.error.info)
    for (const item of data.query.geosearch) {
      const link = document.createElement('a')
      link.href = 'https://ru.wikipedia.org/?curid=' + item.pageid
      link.target = '_blank'
      link.textContent = item.title
      dot([item.lat, item.lon], '#087860', 6).bindPopup(link).addTo(sights)
    }
    el('found').textContent = 'Мест: ' + sights.getLayers().length
  } catch (e) { el('found').textContent = e.message }
  finally { el('find').disabled = false }
}