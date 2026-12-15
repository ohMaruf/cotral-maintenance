import { ComponentFixture, TestBed } from '@angular/core/testing';
import { photo } from '../../core/testing';
import { PhotoViewer } from './photo-viewer';

function key(k: string): void {
  document.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
}

describe('PhotoViewer', () => {
  let fixture: ComponentFixture<PhotoViewer>;
  let el: HTMLElement;
  let closed: number;

  beforeEach(() => {
    fixture = TestBed.createComponent(PhotoViewer);
    el = fixture.nativeElement;
    closed = 0;
    fixture.componentRef.setInput('photos', [photo(1), photo(2, { stop_photo: true }), photo(5)]);
    fixture.componentRef.setInput('current', 2);
    fixture.componentInstance.closed.subscribe(() => closed++);
    fixture.detectChanges();
  });

  afterEach(() => fixture.destroy());

  const shown = () => el.querySelector('.meta strong')?.textContent?.trim();

  it('shows the photo with its metadata', () => {
    expect(shown()).toBe('Photo 2');
    expect(el.textContent).toContain('stop photo');
    expect(el.textContent).toContain('heading 90');
    expect(el.querySelector('.scroller img')?.getAttribute('src')).toBe('/api/media/2');
  });

  it('moves with the arrow keys by position, not by index', () => {
    key('ArrowRight');
    fixture.detectChanges();
    expect(shown()).toBe('Photo 5');
    key('ArrowRight');
    fixture.detectChanges();
    expect(shown()).toBe('Photo 5');
    key('ArrowLeft');
    key('ArrowLeft');
    fixture.detectChanges();
    expect(shown()).toBe('Photo 1');
  });

  it('closes on Escape', () => {
    key('Escape');
    expect(closed).toBe(1);
  });

  it('toggles actual size with f and the button', () => {
    expect(el.querySelector('.stage')?.classList.contains('actual')).toBe(false);
    key('f');
    fixture.detectChanges();
    expect(el.querySelector('.stage')?.classList.contains('actual')).toBe(true);
    el.querySelector<HTMLButtonElement>('header .btn')!.click();
    fixture.detectChanges();
    expect(el.querySelector('.stage')?.classList.contains('actual')).toBe(false);
  });

  it('jumps from the filmstrip', () => {
    el.querySelectorAll<HTMLButtonElement>('.film button')[2].click();
    fixture.detectChanges();
    expect(shown()).toBe('Photo 5');
  });

  it('disables previous on the first photo', () => {
    key('Home');
    fixture.detectChanges();
    expect(el.querySelector<HTMLButtonElement>('.nav.prev')?.disabled).toBe(true);
  });
});
