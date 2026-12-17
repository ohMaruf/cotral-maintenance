import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { DashboardStore } from '../../core/dashboard.store';
import { UiService } from '../../core/ui.service';
import { routerState } from '../../core/testing';
import { Topbar } from './topbar';

describe('Topbar', () => {
  let fixture: ComponentFixture<Topbar>;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    fixture = TestBed.createComponent(Topbar);
  });

  for (const router of [true, false]) {
    it(`offers the Excel export when the router is ${router ? 'on' : 'off'}`, () => {
      TestBed.inject(DashboardStore).state.set(routerState({ router }));
      fixture.detectChanges();
      const link = fixture.nativeElement.querySelector('a[download]') as HTMLAnchorElement;
      expect(link.getAttribute('href')).toBe('/api/results.xlsx');
      expect(link.textContent?.trim()).toBe('Export to Excel');
    });
  }

  it('opens the settings and shows no run name', () => {
    TestBed.inject(DashboardStore).state.set(routerState());
    fixture.detectChanges();
    const ui = TestBed.inject(UiService);
    const button = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
    ).find((b) => b.textContent?.trim() === 'Settings')!;
    button.click();
    expect(ui.settingsOpen()).toBe(true);
    expect((fixture.nativeElement as HTMLElement).querySelector('.run')).toBeNull();
  });
});
