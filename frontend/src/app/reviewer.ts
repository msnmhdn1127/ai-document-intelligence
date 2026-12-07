import { Injectable, effect, signal } from '@angular/core';

/** The reviewer's name, kept in localStorage and attached to every review action. */
@Injectable({ providedIn: 'root' })
export class Reviewer {
  readonly name = signal(localStorage.getItem('docintel.reviewer') ?? '');

  constructor() {
    effect(() => localStorage.setItem('docintel.reviewer', this.name()));
  }
}
