import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { runningStop } from '../../core/testing';
import { AgentCard } from './agent-card';

describe('AgentCard', () => {
  let fixture: ComponentFixture<AgentCard>;
  let el: HTMLElement;
  let cancelled: boolean[];

  const buttons = () => [...el.querySelectorAll<HTMLButtonElement>('footer button')];
  const click = (label: string) => {
    buttons()
      .find((b) => b.textContent?.trim() === label)!
      .click();
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    fixture = TestBed.createComponent(AgentCard);
    el = fixture.nativeElement;
    cancelled = [];
    fixture.componentRef.setInput('stop', runningStop('f1'));
    fixture.componentInstance.cancelRequested.subscribe((v) => cancelled.push(v));
    fixture.detectChanges();
  });

  it('shows name, id, counts, last event and a ticking elapsed time', () => {
    expect(el.textContent).toContain('Stop f1');
    expect(el.textContent).toContain('4 turns');
    expect(el.textContent).toContain('7 photos');
    expect(el.textContent).toContain('sweep(along=10)');
    expect(el.querySelector('.time')?.textContent).toMatch(/1:0\d/);
    expect(el.querySelector('img')?.getAttribute('src')).toBe('/api/live/x/1.jpg');
  });

  it('links to the stop detail', () => {
    expect(el.querySelector('a')?.getAttribute('href')).toBe('/stops/f1');
  });

  it('confirms a plain cancel inline before emitting', () => {
    click('Cancel');
    click('Cancel');
    expect(cancelled).toEqual([]);
    expect(el.textContent).toContain('Cancel f1?');
    click('Yes');
    expect(cancelled).toEqual([false]);
  });

  it('confirms cancel and requeue', () => {
    click('Cancel');
    click('Cancel and requeue');
    click('Yes');
    expect(cancelled).toEqual([true]);
  });

  it('can back out', () => {
    click('Cancel');
    click('Keep running');
    expect(buttons().map((b) => b.textContent?.trim())).toEqual(['Cancel']);
    expect(cancelled).toEqual([]);
  });

  it('hides controls without control permission', () => {
    fixture.componentRef.setInput('canControl', false);
    fixture.detectChanges();
    expect(el.querySelector('footer')).toBeNull();
  });
});
