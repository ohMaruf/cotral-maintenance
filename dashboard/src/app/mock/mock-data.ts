import { AgentEvent, ExploreStatus, Photo } from '../core/api.types';

export interface MockStop {
  stop_id: string;
  name: string;
  lat: number;
  lon: number;
}

const NAMES = [
  'Latina Piazza del Popolo',
  'Latina Via Isonzo',
  'Latina Stazione',
  'Latina Ospedale Goretti',
  'Borgo Piave Chiesa',
  'Borgo Sabotino Bivio',
  'Borgo Grappa Centro',
  'Borgo Podgora',
  'Borgo Montello Scuola',
  'Borgo Faiti Incrocio',
  'Latina Scalo Ferrovia',
  'Latina Via Epitaffio',
  'Latina Lido Capo Portiere',
  'Foce Verde Ponte',
  'Latina Via Piave',
  'Latina Pontina km 71',
  'Cisterna Via Ninfina',
  'Latina Q4 Via Cori',
  'Borgo Bainsizza Bivio',
  'Latina Università',
  'Borgo Isonzo Chiesa',
  'Latina Via del Lido',
  'Latina Mercato',
  'Latina Villaggio Trieste',
  'Borgo San Michele',
  'Borgo Carso Centro',
  'Latina Tor Tre Ponti',
  'Latina Via Aurelia',
  'Latina Centro Commerciale',
  'Borgo Hermada Incrocio',
];

export const MOCK_STOPS: MockStop[] = NAMES.flatMap((name, i) => {
  const col = i % 6;
  const row = Math.floor(i / 6);
  const jitterLat = (((i * 37) % 11) - 5) * 0.0011;
  const jitterLon = (((i * 53) % 13) - 6) * 0.0013;
  const lat = 41.4 + row * 0.0125 + jitterLat;
  const lon = 12.84 + col * 0.0165 + jitterLon;
  return [
    { stop_id: `f${2100 + i * 2}`, name, lat, lon },
    { stop_id: `f${2101 + i * 2}`, name, lat: lat + 0.00012, lon: lon + 0.0001 },
  ];
});

const STREETS = [
  'Roma',
  'Piave',
  'Isonzo',
  'Cori',
  'Epitaffio',
  'Lido',
  'Mediana',
  'Sezze',
  'Pontina',
  'Appia',
];

const FILLER = Array.from({ length: 3000 }, (_, i): MockStop[] => {
  const random = rng(900 + i);
  const lat = 41.34 + random() * 0.22;
  const lon = 12.78 + random() * 0.3;
  const name = `Filler ${STREETS[i % STREETS.length]} ${Math.floor(i / STREETS.length)}`;
  const base = { name, lat, lon };
  const first = { stop_id: `f${6000 + i * 2}`, ...base };
  return i % 4 === 0
    ? [first, { stop_id: `f${6001 + i * 2}`, name, lat: lat + 0.00012, lon: lon + 0.0001 }]
    : [first];
}).flat();

MOCK_STOPS.push(...FILLER);

export function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function seedOf(stopId: string): number {
  return [...stopId].reduce((acc, c) => (acc * 31 + c.charCodeAt(0)) >>> 0, 7);
}

export const IMAGE_COUNT = 13;
export const TOWARD = ['sweep', 'sweep', 'candidate 1', 'candidate 2', 'zoom'];

export function mockPhoto(stopId: string, index: number, random: () => number): Photo {
  const image = ((seedOf(stopId) + index * 5) % IMAGE_COUNT) + 1;
  return {
    index,
    url: `/mock-assets/p${image}.jpg`,
    pano_id: `CAoSLEFGMVFpcE${Math.floor(random() * 1e6)}`,
    date: `202${Math.floor(random() * 5)}-0${1 + Math.floor(random() * 9)}`,
    heading: Math.round(random() * 360),
    fov: [30, 60, 90][Math.floor(random() * 3)],
    pitch: Math.round((random() - 0.4) * 30),
    width: 960,
    height: 960,
    lat: null,
    lon: null,
    along: Math.round(random() * 400),
    toward: TOWARD[Math.floor(random() * TOWARD.length)],
    stop_photo: false,
    sky_photo: false,
  };
}

const TITLES = [
  (r: () => number) =>
    `sweep(along=${Math.round(r() * 300)}, side=${r() > 0.5 ? 'right' : 'left'})`,
  (r: () => number) => `look(heading=${Math.round(r() * 360)}, fov=60)`,
  (r: () => number) => `move(along=${Math.round(r() * 300)})`,
  (r: () => number) => `zoom(photo=${1 + Math.floor(r() * 10)})`,
  (r: () => number) => `aerial(radius=${50 + Math.round(r() * 100)})`,
];

export function mockEvent(
  turn: number,
  photos: number[],
  random: () => number,
  at: string,
  kind?: AgentEvent['kind'],
): AgentEvent {
  if (kind === 'confirm' || random() < 0.12) {
    const n = photos[0] ?? turn;
    return {
      at,
      kind: 'confirm',
      turn,
      title: `confirmer: ${random() > 0.4 ? 'match' : 'no match'} on photo ${n}`,
      detail:
        'The pole carries a blue Cotral plate and a shelter is visible behind it.\nplate_text: CO.TRA.L',
      photos,
    };
  }
  if (random() < 0.06) {
    return {
      at,
      kind: 'error',
      turn,
      title: 'capture timed out',
      detail: 'Error: capture slot 2 did not answer within 20 s\nretrying with a fresh panorama',
      photos: [],
    };
  }
  const title = TITLES[Math.floor(random() * TITLES.length)](random);
  return {
    at,
    kind: 'turn',
    turn,
    title,
    detail: `${title}\n-> ${photos.length} photo(s)\nreasoning: the road bends here, checking the opposite verge before moving along.`,
    photos,
  };
}

export function mockOutcome(random: () => number): ExploreStatus {
  const r = random();
  if (r < 0.55) return 'found';
  if (r < 0.8) return 'not_found';
  if (r < 0.92) return 'no_imagery';
  return 'error';
}
