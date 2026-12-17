import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Photo, StopDetail } from '../../core/api.types';
import { StopPage } from './stop-page';

function photo(index: number, stop: boolean): Photo {
  return {
    index,
    url: `/api/media/${index}`,
    pano_id: null,
    date: null,
    heading: null,
    fov: null,
    pitch: null,
    width: null,
    height: null,
    lat: null,
    lon: null,
    along: null,
    toward: null,
    stop_photo: stop,
    sky_photo: false,
  };
}

function detail(over: Partial<StopDetail>): StopDetail {
  return {
    stop_id: 's1',
    name: 'Via Roma',
    gtfs_lat: 41.9,
    gtfs_lon: 12.5,
    start: null,
    queue: null,
    live: false,
    result: null,
    outcome: {
      status: 'found',
      reason: null,
      lat: 41.9,
      lon: 12.5,
      evidence: 'cotral_sign',
      plate_text: 'NF 3297',
    },
    photos: [1, 2, 3, 4, 5].map((i) => ({
      ...photo(i, i === 2 || i === 3),
      sky_photo: i > 3,
      heading: i === 4 ? 90 : null,
    })),
    events: [],
    aerial_url: null,
    map_urls: [],
    summary: {
      scan_date: '2025-07',
      position_exact: true,
      maps_url: 'https://maps.example/m',
      street_view_url: 'https://maps.example/sv',
      score: {
        condition: 40,
        level: 'Poor',
        elements: [
          { key: 'shelter', label: 'Shelter', points: null, level: null, absent: true },
          { key: 'seating', label: 'Seating', points: 30, level: 'Poor', absent: false },
        ],
        missing: ['Shelter'],
        needs_review: false,
        review_reason: null,
      },
    },
    ...over,
  };
}

describe('StopPage', () => {
  let fixture: ComponentFixture<StopPage>;
  let http: HttpTestingController;
  const el = () => fixture.nativeElement as HTMLElement;

  function load(d: StopDetail): void {
    fixture = TestBed.createComponent(StopPage);
    fixture.componentRef.setInput('id', 's1');
    fixture.detectChanges();
    http.expectOne('/api/stops/s1').flush(d);
    fixture.detectChanges();
  }

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    http = TestBed.inject(HttpTestingController);
  });

  it('leads with the outcome and shows the stop photos large and clickable', () => {
    load(detail({}));
    expect(el().querySelector('.verdict h2')?.textContent).toContain('Stop found');
    const tiles = el().querySelectorAll('.proof-tile');
    expect(tiles.length).toBe(4);
    const captions = Array.from(el().querySelectorAll('.proof-cap')).map((c) => c.textContent);
    expect(captions).toEqual([
      'The stop',
      'The stop',
      'Along the road, facing east',
      'Along the road',
    ]);
    (tiles[0] as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(el().querySelector('app-photo-viewer')).not.toBeNull();
  });

  it('shows the facts, the links and the score in plain words', () => {
    load(detail({}));
    const text = el().textContent ?? '';
    expect(text).toContain('41.900000, ');
    expect(text).toContain('from the timetable position');
    expect(text).toContain('NF 3297');
    expect(text).toContain('July 2025');
    const missing = el().querySelector('app-condition-card li.missing');
    expect(missing?.textContent).toContain('Shelter');
    expect(missing?.textContent).toContain('Missing');
    const lamp = el().querySelectorAll('app-condition-card li')[2];
    expect(lamp.textContent).toContain('Street lamp');
    expect(lamp.textContent).toContain('Present');
    expect(lamp.textContent).not.toContain('/ 4');
    expect(text).toContain('Each part is worth 33 points');
    expect(lamp.textContent?.replace(/\s+/g, ' ')).toContain('33 / 33');
    expect(text).toContain('Poor');
    const links = Array.from(el().querySelectorAll<HTMLAnchorElement>('.links a'));
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      'https://maps.example/m',
      'https://maps.example/sv',
    ]);
  });

  it('keeps the technical detail in a collapsed section when the stop has an outcome', () => {
    load(detail({}));
    const how = el().querySelector('details.how') as HTMLDetailsElement;
    expect(how.open).toBe(false);
    expect(how.textContent).toContain('How the AI searched');
  });

  it('opens the technical detail while the AI is still working', () => {
    load(detail({ live: true, outcome: null, summary: null, photos: [photo(1, false)] }));
    expect(el().querySelector('.verdict h2')?.textContent).toContain('Searching for the stop');
    expect((el().querySelector('details.how') as HTMLDetailsElement).open).toBe(true);
    expect(el().querySelector('.proof')).toBeNull();
  });

  it('explains a stop that was not found', () => {
    load(
      detail({
        outcome: {
          status: 'not_found',
          reason: 'turn cap',
          lat: null,
          lon: null,
          evidence: null,
          plate_text: null,
        },
        photos: [photo(1, false)],
      }),
    );
    expect(el().querySelector('.verdict h2')?.textContent).toContain('Stop not found');
    expect(el().textContent).toContain('Estimated from the timetable');
    expect(el().querySelector('.proof')).toBeNull();
  });
});
