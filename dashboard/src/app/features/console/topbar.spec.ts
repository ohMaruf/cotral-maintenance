import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { DashboardStore } from '../../core/dashboard.store';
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
});
