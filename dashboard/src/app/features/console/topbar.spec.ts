import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { HttpTestingController } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { DashboardStore } from '../../core/dashboard.store';
import { ToastService } from '../../core/toast.service';
import { UiService } from '../../core/ui.service';
import { routerState } from '../../core/testing';
import { Topbar } from './topbar';

describe('Topbar', () => {
  let fixture: ComponentFixture<Topbar>;

  const exportButton = () =>
    Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button')).find((b) =>
      /Export to Excel|Making the file/.test(b.textContent ?? ''),
    )!;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    fixture = TestBed.createComponent(Topbar);
  });

  for (const router of [true, false]) {
    it(`offers the Excel export when the router is ${router ? 'on' : 'off'}`, () => {
      TestBed.inject(DashboardStore).state.set(routerState({ router }));
      fixture.detectChanges();
      const button = exportButton();
      expect(button.textContent?.trim()).toBe('Export to Excel');
    });
  }

  it('shows the file is being made, ignores a second click, and reports a failure', async () => {
    TestBed.inject(DashboardStore).state.set(routerState());
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    exportButton().click();
    exportButton().click();
    fixture.detectChanges();
    expect(exportButton().textContent?.trim()).toBe('Making the file');
    expect(exportButton().getAttribute('aria-busy')).toBe('true');
    const request = http.expectOne('/api/results.xlsx');
    request.error(new ProgressEvent('error'), { status: 500 });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(exportButton().textContent?.trim()).toBe('Export to Excel');
    expect(TestBed.inject(ToastService).toasts()[0].text).toContain('could not be made');
  });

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
