import { Injectable, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { ApiService, errorMessage } from './api.service';
import { ToastService } from './toast.service';

@Injectable({ providedIn: 'root' })
export class ExportService {
  private readonly api = inject(ApiService);
  private readonly toasts = inject(ToastService);
  readonly exporting = signal(false);

  async download(): Promise<void> {
    if (this.exporting()) return;
    this.exporting.set(true);
    try {
      const response = await firstValueFrom(this.api.exportExcel());
      const name = /filename="?([^";]+)"?/.exec(
        response.headers.get('content-disposition') ?? '',
      )?.[1];
      const url = URL.createObjectURL(response.body as Blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = name ?? 'results.xlsx';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (error) {
      this.toasts.error(`The Excel file could not be made. ${errorMessage(error)}`);
    } finally {
      this.exporting.set(false);
    }
  }
}
