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

async function getJSON(url) {
  const response = await fetch(url)
  if (!response.ok) throw Error('HTTP ' + response.status)
  return response.json()
}

const query = '[out:json];node[amenity=cafe][name](59.933,30.323,59.943,30.344);out body;'
const api = 'https://maps.mail.ru/osm/tools/overpass/api/interpreter?data='
const cafesURL = api + encodeURIComponent(query)

panel('02 / Кафе', `
  <button id="load">Найти кафе</button>
  <button id="heat">Плотность</button>
  <output id="count">Данные OpenStreetMap</output>`)
let cafes = []

el('load').onclick = async () => {
  el('load').disabled = true
  el('count').textContent = 'Ищем…'
  try {
    const data = await getJSON(cafesURL)
    cafes = data.elements
    el('count').textContent = 'Найдено: ' + cafes.length
    if (typeof drawCafes === 'function') drawCafes()
  } catch (e) {
    el('count').textContent = 'Ошибка: ' + e.message
  } finally { el('load').disabled = false }
}

const spots = L.layerGroup().addTo(map)
let heat

function drawCafes() {
  spots.clearLayers().addTo(map)
  if (heat) heat.remove()
  const points = []
  for (const cafe of cafes) {
    const pos = [cafe.lat, cafe.lon]
    const tag = document.createElement('b')
    tag.textContent = cafe.tags.name
    dot(pos, '#2939b6', 5).bindPopup(tag).addTo(spots)
    points.push(pos)
  }
  heat = L.heatLayer(points, {radius: 30, blur: 20, maxZoom: 16})
}

el('heat').onclick = () => {
  if (!heat) return
  if (map.hasLayer(spots)) {
    spots.remove()
    heat.addTo(map)
  } else {
    heat.remove()
    spots.addTo(map)
  }
}

function action(id, label, fn) {
  const btn = document.createElement('button')
  btn.textContent = label
  btn.onclick = fn
  el(id).before(btn)
}

action('count', 'GeoJSON ↓', () => {
  if (!cafes.length) return
  const features = cafes.map(c => ({
    type: 'Feature', properties: {name: c.tags.name},
    geometry: {type: 'Point', coordinates: [c.lon, c.lat]}
  }))
  const data = {type: 'FeatureCollection', features}
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data)]))
  link.download = 'cafes.geojson'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
})

function nearby(list, center, radius) {
  return list.filter(c =>
    map.distance([c.lat, c.lon], center) <= radius
  ).length
}

action('count', 'В 300 м', () => {
  if (!cafes.length) return
  el('count').textContent = 'В 300 м от музея: ' + nearby(cafes, museum, 300)
})

const routeBase = 'https://router.project-osrm.org/route/v1/driving/'
const coords = [museum, theatre].map(p =>
  [...p].reverse().join(',')).join(';')
const routeURL = routeBase + coords + '?overview=full&geometries=geojson'

panel('03 / Поездка', `
  <button id="drive">Маршрут А → Б</button>
  <input id="rate" type="number" min="0" step="1" placeholder="Цена за км, ₽" aria-label="Цена километра">
  <output id="info">Автомобиль · OSRM</output>
  <output id="cost"></output>`)
let trip

const savedRate = localStorage.getItem('kmRate')
if (savedRate !== null) el('rate').value = savedRate

function showCost() {
  if (!trip) {
    el('cost').textContent = ''
    return
  }
  const raw = el('rate').value.trim()
  if (raw === '') {
    el('cost').textContent = 'Укажите цену за км'
    return
  }
  const rate = Number(raw)
  if (Number.isNaN(rate) || rate < 0) {
    el('cost').textContent = 'Некорректная цена'
    return
  }
  const total = (trip.distance / 1000) * rate
  el('cost').textContent = 'Стоимость: ' + total.toFixed(2) + ' ₽'
}

el('rate').oninput = () => {
  localStorage.setItem('kmRate', el('rate').value.trim())
  showCost()
}

el('drive').onclick = async () => {
  el('drive').disabled = true
  el('info').textContent = 'Строим…'
  try {
    const data = await getJSON(routeURL)
    if (!data.routes?.length) throw Error('Нет пути')
    trip = data.routes[0]
    el('info').textContent = Math.round(trip.distance) + ' м · ' +
      Math.ceil(trip.duration / 60) + ' мин'
    showCost()
    if (typeof paint === 'function') paint()
  } catch (e) { el('info').textContent = e.message }
  finally { el('drive').disabled = false }
}

let road, car, path, frame
function paint() {
  cancelAnimationFrame(frame)
  if (road) road.remove()
  if (car) car.remove()
  road = L.geoJSON(trip.geometry, {
    color: orange, weight: 5
  }).addTo(map)
  path = trip.geometry.coordinates.map(([x, y]) => [y, x])
  car = dot(path[0], '#172529', 10).addTo(map)
  map.fitBounds(road.getBounds(), {padding: [42, 42], maxZoom: 17})
}

action('info', 'Пуск', () => {
  if (!car) return
  cancelAnimationFrame(frame)
  const start = performance.now()
  function move(now) {
    const t = Math.max(0, Math.min(1, (now - start) / 8000))
    const i = Math.floor(t * (path.length - 1))
    car.setLatLng(path[i])
    if (t < 1) frame = requestAnimationFrame(move)
  }
  frame = requestAnimationFrame(move)
})
